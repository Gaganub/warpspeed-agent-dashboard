import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import WorkflowDAGView from './components/WorkflowDAGView';
import ExecutionTraceLog from './components/ExecutionTraceLog';
import AgentMetricsBar from './components/AgentMetricsBar';
import ApprovalGateModal from './components/ApprovalGateModal';
import ErrorBoundary from './components/ErrorBoundary';
import LeftRail from './components/LeftRail';
import InspectorPanel from './components/InspectorPanel';
import CommandPalette, { type PaletteAction } from './components/CommandPalette';
import Toasts from './components/Toasts';
import { DEMO_OUTPUTS, DEMO_WORKFLOWS, stepsByLevel } from './data/demoTraces';
import { useRunHistory, type HistoryRun } from './hooks/useRunHistory';
import { useRunStream } from './hooks/useRunStream';
import { useTheme } from './hooks/useTheme';
import { useToasts } from './hooks/useToasts';
import type { StepState, StepStatus, TraceEvent, Workflow } from './types';
import { stepCostUsd } from './types';

type Mode = 'demo' | 'live';

const LIVE_API_KEY = import.meta.env.VITE_API_KEY ?? '';

function apiHeaders(extra?: Record<string, string>): Record<string, string> {
  return { ...(LIVE_API_KEY ? { 'X-API-Key': LIVE_API_KEY } : {}), ...(extra ?? {}) };
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function freshStates(wf: Workflow): StepState[] {
  return wf.steps.map((step) => ({ step, status: 'pending' as StepStatus }));
}

function Dashboard() {
  const params = useMemo(() => new URLSearchParams(window.location.search), []);
  const { theme, toggleTheme } = useTheme();
  const { toasts, push: pushToast, dismiss: dismissToast } = useToasts();
  const { history: liveHistory, refresh: refreshHistory, loadRun } = useRunHistory();
  const [workflow, setWorkflow] = useState<Workflow>(() => {
    const id = params.get('workflow');
    return DEMO_WORKFLOWS.find((w) => w.id === id) ?? DEMO_WORKFLOWS[0];
  });
  const [mode, setMode] = useState<Mode>(params.get('mode') === 'live' ? 'live' : 'demo');
  const [states, setStates] = useState<StepState[]>(() => freshStates(workflow));
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(workflow.steps[0]?.id ?? null);
  const [runStatus, setRunStatus] = useState<string>('idle');
  const [notice, setNotice] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [wallMs, setWallMs] = useState<number | undefined>(undefined);
  const [booted, setBooted] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [needsResume, setNeedsResume] = useState(false);
  const [demoHistory, setDemoHistory] = useState<HistoryRun[]>([]);
  const [gateInfo, setGateInfo] = useState<{
    stepId: string;
    token: string;
    expiresAt: number | null;
  } | null>(null);

  const runSeq = useRef(0);
  const approvalResolve = useRef<((ok: boolean) => void) | null>(null);
  const liveRunId = useRef<string | null>(null);
  const wallStart = useRef<number>(0);
  const runningRef = useRef(false);
  const lastSeq = useRef(0);
  const streamCloseRef = useRef<(() => void) | null>(null);
  useEffect(() => {
    runningRef.current = running;
  }, [running]);
  useEffect(() => {
    const id = setTimeout(() => setBooted(true), 250);
    return () => clearTimeout(id);
  }, []);

  const gateState = states.find((s) => s.status === 'awaiting_approval') ?? null;

  const pushEvent = useCallback((e: TraceEvent) => {
    setEvents((prev) => [...prev.slice(-120), { ...e, ts: e.ts ?? Date.now() }]);
  }, []);

  const patchStep = useCallback((id: string, patch: Partial<StepState>) => {
    setStates((prev) => prev.map((s) => (s.step.id === id ? { ...s, ...patch } : s)));
  }, []);

  /* Live SSE event handling (transport owned by useRunStream). */
  const onLiveEvent = useCallback(
    (e: TraceEvent) => {
      if (typeof e.seq === 'number') lastSeq.current = e.seq;
      if (e.type !== 'resync_required') pushEvent(e);
      else pushEvent({ type: 'resync_required', message: 'slow-consumer resync — reloading run state' });
      if (e.type === 'run_completed' || e.type === 'run_cancelled') {
        setWallMs(Date.now() - wallStart.current);
        setRunStatus(
          typeof e.status === 'string' ? e.status : e.type === 'run_cancelled' ? 'cancelled' : 'completed',
        );
        setRunning(false);
        setGateInfo(null);
        streamCloseRef.current?.();
        pushToast(
          e.type === 'run_cancelled' ? 'Live run cancelled.' : 'Live run completed.',
          e.type === 'run_cancelled' ? 'warn' : 'success',
        );
        return;
      }
      if (!e.step_id) return;
      switch (e.type) {
        case 'step_started':
          patchStep(e.step_id, { status: 'running', attempts: e.attempts ?? e.attempt ?? 1 });
          break;
        case 'step_retry':
          patchStep(e.step_id, { attempts: (e.attempts ?? e.attempt ?? 1) + 1 });
          break;
        case 'step_completed':
          patchStep(e.step_id, {
            status: 'completed',
            latency_ms: e.latency_ms,
            tokens: e.tokens,
            attempts: e.attempts ?? 1,
            output: e.output,
          });
          break;
        case 'step_failed':
          patchStep(e.step_id, { status: 'failed', error: e.error, attempts: e.attempts });
          break;
        case 'step_skipped':
          patchStep(e.step_id, { status: 'skipped' });
          break;
        case 'step_cancelled':
          patchStep(e.step_id, { status: 'cancelled', error: 'run cancelled' });
          break;
        case 'step_rejected':
          patchStep(e.step_id, { status: 'rejected', error: 'Rejected at approval gate' });
          setGateInfo(null);
          break;
        case 'approval_required':
          patchStep(e.step_id, { status: 'awaiting_approval' });
          setSelectedId(e.step_id);
          setRunStatus('awaiting approval');
          setGateInfo({
            stepId: e.step_id,
            token: e.approval_token ?? '',
            expiresAt: e.expires_at ?? null,
          });
          pushToast('Approval gate: a high-risk step is waiting for your decision.', 'warn');
          break;
        case 'approval_applied':
        case 'approval_granted':
          setRunStatus('running');
          setGateInfo(null);
          break;
        case 'approval_expired':
          patchStep(e.step_id, { status: 'rejected', error: 'Gate expired — auto-rejected' });
          setGateInfo(null);
          pushToast('Approval gate expired — step auto-rejected (audit-logged).', 'error');
          break;
      }
    },
    [patchStep, pushEvent, pushToast],
  );

  const stream = useRunStream({ onEvent: onLiveEvent, isRunning: () => runningRef.current });
  useEffect(() => {
    streamCloseRef.current = stream.close;
  }, [stream.close]);
  useEffect(() => {
    if (stream.sseDown) pushToast('SSE disconnected — auto-reconnecting with Last-Event-ID replay.', 'warn');
  }, [stream.sseDown, pushToast]);

  const reset = useCallback(
    (wf: Workflow) => {
      runSeq.current += 1;
      stream.close();
      liveRunId.current = null;
      approvalResolve.current = null;
      setWorkflow(wf);
      setStates(freshStates(wf));
      setEvents([]);
      setSelectedId(wf.steps[0]?.id ?? null);
      setRunStatus('idle');
      setRunning(false);
      setWallMs(undefined);
      setNotice(null);
      setGateInfo(null);
      setNeedsResume(false);
    },
    [stream],
  );

  /* ------------------------------------------------------------------ */
  /* Demo Mode simulation — mirrors backend DAGRunner semantics          */
  /* ------------------------------------------------------------------ */
  const startDemo = useCallback(
    async (wf: Workflow) => {
      const seq = ++runSeq.current;
      setStates(freshStates(wf));
      setEvents([]);
      setSelectedId(wf.steps[0]?.id ?? null);
      setRunStatus('running');
      setRunning(true);
      setWallMs(undefined);
      wallStart.current = Date.now();
      pushEvent({
        type: 'run_started',
        message: `Demo Mode — ${wf.name} (${wf.steps.length} steps, zero API keys)`,
      });

      const statusById = new Map<string, StepStatus>(wf.steps.map((s) => [s.id, 'pending']));
      const isStale = () => seq !== runSeq.current;
      const setStatus = (id: string, status: StepStatus, extra: Partial<StepState> = {}) => {
        statusById.set(id, status);
        patchStep(id, { status, ...extra });
      };

      for (const level of stepsByLevel(wf.steps)) {
        if (isStale()) return;
        const runnable: typeof level = [];
        for (const step of level) {
          const blocked = step.depends_on.some((d) => statusById.get(d) !== 'completed');
          if (blocked) {
            setStatus(step.id, 'skipped');
            pushEvent({ type: 'step_skipped', step_id: step.id, agent: step.agent });
          } else {
            runnable.push(step);
          }
        }

        // Human-in-the-loop gates pause the level before execution.
        for (const step of runnable.filter((s) => s.requires_approval)) {
          if (isStale()) return;
          setStatus(step.id, 'awaiting_approval');
          setSelectedId(step.id);
          setRunStatus('awaiting approval');
          setGateInfo({
            stepId: step.id,
            token: 'demo',
            expiresAt: step.approval_expiry_s ? Date.now() + step.approval_expiry_s * 1000 : null,
          });
          pushEvent({
            type: 'approval_required',
            step_id: step.id,
            agent: step.agent,
            task: step.task,
            model: step.model,
            est_tokens: step.approx_input_tokens + step.approx_output_tokens,
            payload: { step_id: step.id, agent: step.agent, model: step.model, depends_on: step.depends_on },
          });
          const ok = await new Promise<boolean>((resolve) => {
            approvalResolve.current = resolve;
          });
          approvalResolve.current = null;
          setGateInfo(null);
          if (isStale()) return;
          setRunStatus('running');
          if (!ok) {
            setStatus(step.id, 'rejected', { error: 'Rejected by operator at approval gate' });
            pushEvent({ type: 'step_rejected', step_id: step.id, agent: step.agent });
            pushToast('Gate rejected — downstream steps skipped safely.', 'warn');
          } else {
            pushEvent({
              type: 'approval_applied',
              step_id: step.id,
              agent: step.agent,
              decision: 'approve',
              actor: 'demo-operator',
            });
            pushEvent({ type: 'approval_granted', step_id: step.id, agent: step.agent });
            pushToast('Gate approved — run resumed.', 'success');
          }
        }

        const executable = runnable.filter((s) => statusById.get(s.id) !== 'rejected');
        await Promise.all(
          executable.map(async (step) => {
            if (isStale()) return;
            setStatus(step.id, 'running');
            // Adversarial demo path: steps flagged flaky_first_attempt fail
            // attempt 1 (simulated upstream 503); the bounded retry succeeds.
            const flaky = step.flaky_first_attempt ?? step.id === 'technical';
            pushEvent({ type: 'step_started', step_id: step.id, agent: step.agent, attempts: 1 });
            await sleep(Math.max(450, step.latency_ms / 1.6));
            if (isStale()) return;
            if (flaky) {
              pushEvent({
                type: 'step_retry',
                step_id: step.id,
                agent: step.agent,
                attempts: 1,
                error: 'upstream 503 (simulated) — full-jitter retry',
              });
              pushEvent({ type: 'step_started', step_id: step.id, agent: step.agent, attempts: 2 });
              await sleep(Math.max(400, step.latency_ms / 2.2));
              if (isStale()) return;
            }
            const tokens = step.approx_input_tokens + step.approx_output_tokens;
            const output = (DEMO_OUTPUTS[step.id] ?? { summary: `${step.agent} completed.` }) as Record<
              string,
              unknown
            >;
            setStatus(step.id, 'completed', {
              latency_ms: step.latency_ms,
              tokens,
              input_tokens: step.approx_input_tokens,
              output_tokens: step.approx_output_tokens,
              attempts: flaky ? 2 : 1,
              output,
              usd: stepCostUsd(step),
            });
            pushEvent({
              type: 'step_completed',
              step_id: step.id,
              agent: step.agent,
              latency_ms: step.latency_ms,
              tokens,
              attempts: flaky ? 2 : 1,
              output,
            });
          }),
        );
        if (level.some((s) => s.requires_approval) && executable.length)
          setSelectedId(executable[executable.length - 1].id);
      }

      if (isStale()) return;
      setWallMs(Date.now() - wallStart.current);
      const anyRejected = [...statusById.values()].includes('rejected');
      const anyFailed = [...statusById.values()].includes('failed');
      const finalStatus = anyFailed ? 'failed' : anyRejected ? 'completed*' : 'completed';
      setRunStatus(finalStatus);
      setRunning(false);
      setDemoHistory((prev) =>
        [{ run_id: `demo-${seq}`, status: finalStatus, workflow_id: wf.id }, ...prev].slice(0, 24),
      );
      pushToast(
        anyRejected ? 'Demo run finished — gate rejected, downstream skipped.' : 'Demo run completed.',
        anyRejected ? 'warn' : 'success',
      );
      pushEvent({
        type: 'run_completed',
        message: anyRejected
          ? 'completed* — gate rejected, downstream skipped safely'
          : 'all steps completed',
      });
    },
    [patchStep, pushEvent, pushToast],
  );

  /* ------------------------------------------------------------------ */
  /* Live backend mode — FastAPI + SSE                                   */
  /* ------------------------------------------------------------------ */
  const startLive = useCallback(
    async (wf: Workflow) => {
      setNotice(null);
      setNeedsResume(false);
      stream.setSseDown(false);
      setGateInfo(null);
      lastSeq.current = 0;
      let runId: string;
      try {
        const res = await fetch('/v1/runs', {
          method: 'POST',
          headers: apiHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ workflow_id: wf.id }),
        });
        if (!res.ok) throw new Error(`backend responded ${res.status}`);
        runId = ((await res.json()) as { run_id: string }).run_id;
      } catch {
        setNotice(
          'Live backend unreachable at /v1 — falling back to Demo Mode. Start it with: uvicorn backend.main:app --port 8000',
        );
        setMode('demo');
        void startDemo(wf);
        return;
      }
      liveRunId.current = runId;
      runSeq.current += 1;
      setStates(freshStates(wf));
      setEvents([]);
      setRunStatus('running');
      setRunning(true);
      runningRef.current = true;
      wallStart.current = Date.now();
      pushEvent({ type: 'run_started', message: `Live run ${runId} via FastAPI SSE (/v1)` });
      stream.connect(runId, { apiKey: LIVE_API_KEY });
      void refreshHistory();
    },
    [pushEvent, refreshHistory, startDemo, stream],
  );

  const handleApprove = useCallback(
    async (ok: boolean) => {
      if (mode === 'live' && liveRunId.current) {
        const info = gateInfo;
        if (!info?.token) {
          setNotice('No approval token for this gate — it may already be decided. Reconnecting stream…');
          stream.connect(liveRunId.current, { apiKey: LIVE_API_KEY });
          return;
        }
        try {
          const res = await fetch(`/v1/runs/${liveRunId.current}/approve`, {
            method: 'POST',
            headers: apiHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify({
              token: info.token,
              step_id: info.stepId,
              decision: ok ? 'approve' : 'reject',
              actor: 'operator-ui',
            }),
          });
          const decisionBody = (await res
            .clone()
            .json()
            .catch(() => null)) as {
            detail?: string;
            applied?: string;
          } | null;
          if (!res.ok) {
            const detail = decisionBody?.detail ?? `HTTP ${res.status}`;
            setNotice(
              `Approval refused (${detail}) — token is single-use; the gate may already be decided or expired.`,
            );
            pushToast('Approval refused — see notice above.', 'error');
          } else if (decisionBody?.applied === 'stored') {
            // Backend restarted mid-gate: the decision is persisted+audit-logged,
            // but no runner is live — offer checkpoint resume (recovery UX).
            setNeedsResume(true);
            pushToast('Decision saved after restart — resume the run from its checkpoint.', 'warn');
          }
        } catch {
          setNotice('Could not reach backend to record approval.');
        }
        return;
      }
      const resolve = approvalResolve.current;
      approvalResolve.current = null;
      resolve?.(ok);
    },
    [mode, gateInfo, stream, pushToast],
  );

  const handleGateExpire = useCallback(() => {
    if (mode === 'live') {
      setGateInfo(null);
      setNotice('Approval gate expired — the backend auto-rejected it (audit-logged).');
      return;
    }
    pushEvent({ type: 'approval_expired', step_id: gateInfo?.stepId, agent: gateState?.step.agent });
    pushToast('Demo gate expired — step auto-rejected, downstream skipped.', 'error');
    setGateInfo(null);
    const resolve = approvalResolve.current;
    approvalResolve.current = null;
    resolve?.(false);
  }, [mode, gateInfo, gateState, pushEvent, pushToast]);

  const resumeLiveRun = useCallback(async () => {
    if (!liveRunId.current) return;
    try {
      const res = await fetch(`/v1/runs/${liveRunId.current}/resume`, {
        method: 'POST',
        headers: apiHeaders(),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setNeedsResume(false);
      setRunning(true);
      runningRef.current = true;
      setRunStatus('running');
      pushEvent({ type: 'run_started', message: 'Run resumed from checkpoint after restart' });
      stream.connect(liveRunId.current, { apiKey: LIVE_API_KEY });
      pushToast('Run resumed from checkpoint — completed steps replayed, not re-executed.', 'success');
    } catch {
      setNotice('Could not resume the run — is the backend up?');
    }
  }, [pushEvent, pushToast, stream]);

  const cancelLiveRun = useCallback(async () => {
    if (!liveRunId.current) return;
    try {
      const res = await fetch(`/v1/runs/${liveRunId.current}/cancel`, {
        method: 'POST',
        headers: apiHeaders(),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setNotice('Cancel requested — run is tearing down (status: cancelled).');
    } catch {
      setNotice('Could not reach backend to cancel the run.');
    }
  }, []);

  useEffect(() => {
    if (mode === 'live') void refreshHistory();
  }, [mode, refreshHistory]);

  const loadHistoricalRun = useCallback(
    async (id: string) => {
      const data = await loadRun(id);
      if (!data) {
        setNotice(`Could not load run ${id}.`);
        return;
      }
      runSeq.current += 1;
      stream.close();
      setStates((prev) =>
        prev.map((s) => {
          const r = data.results?.[s.step.id];
          return r
            ? {
                ...s,
                status: r.status as StepStatus,
                output: r.output,
                latency_ms: r.latency_ms,
                tokens: r.tokens,
                attempts: r.attempts,
                error: r.error,
              }
            : s;
        }),
      );
      setEvents([
        {
          type: 'run_started',
          message: `Loaded historical run ${id} from checkpoint store (status: ${data.status ?? '?'})`,
          ts: Date.now(),
        },
      ]);
      setRunStatus(data.status ?? 'history');
      setRunning(false);
      setGateInfo(null);
      setNotice(null);
    },
    [loadRun, stream],
  );

  /* Auto-start demo on first load so the dashboard is alive immediately. */
  useEffect(() => {
    if (params.get('autorun') === '0') return;
    if (mode === 'demo') {
      const t = setTimeout(() => void startDemo(workflow), 350);
      return () => clearTimeout(t);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const chooseWorkflow = (wf: Workflow) => {
    reset(wf);
    setTimeout(() => {
      if (mode === 'demo') void startDemo(wf);
      else void startLive(wf);
    }, 50);
  };

  const rerun = () => {
    if (mode === 'demo') void startDemo(workflow);
    else void startLive(workflow);
  };

  const sequentialMs = workflow.steps.reduce((a, s) => a + s.latency_ms, 0);
  const parallelFloor = useMemo(() => {
    const byId = new Map(workflow.steps.map((s) => [s.id, s]));
    const memo = new Map<string, number>();
    const longest = (id: string): number => {
      if (memo.has(id)) return memo.get(id)!;
      const s = byId.get(id)!;
      const v = s.latency_ms + (s.depends_on.length ? Math.max(...s.depends_on.map(longest)) : 0);
      memo.set(id, v);
      return v;
    };
    return workflow.steps.length ? Math.max(...workflow.steps.map((s) => longest(s.id))) : 0;
  }, [workflow]);

  /* ⌘K / Ctrl+K command palette */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const paletteActions = useMemo<PaletteAction[]>(
    () => [
      ...DEMO_WORKFLOWS.map((wf) => ({
        id: `run-${wf.id}`,
        label: `Run scenario: ${wf.name}`,
        hint: wf.id,
        run: () => chooseWorkflow(wf),
      })),
      { id: 'rerun', label: 'Run current workflow again', run: rerun },
      { id: 'reset', label: 'Reset dashboard', run: () => reset(workflow) },
      {
        id: 'theme',
        label: theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme',
        run: toggleTheme,
      },
      {
        id: 'mode',
        label: mode === 'demo' ? 'Switch to Live API mode' : 'Switch to Demo Mode',
        run: () => {
          setMode(mode === 'demo' ? 'live' : 'demo');
          setNotice(null);
        },
      },
      { id: 'history', label: 'Refresh run history', hint: 'live', run: () => void refreshHistory() },
    ],
    // chooseWorkflow/rerun close over current state intentionally
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [mode, theme, workflow, refreshHistory, reset, toggleTheme],
  );

  const railHistory = mode === 'live' ? liveHistory : demoHistory;
  const onSelectRailRun = (run: HistoryRun) => {
    if (mode === 'live') void loadHistoricalRun(run.run_id);
    else pushToast(`Demo session run ${run.run_id} (${run.status}) — recorded locally.`, 'info');
  };

  return (
    <div className="mx-auto min-h-screen w-full max-w-[1600px] px-4 pb-10 pt-4 sm:px-6">
      {/* Header */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 via-sky-500 to-orange-500 text-2xl shadow-glow">
            ⚡
          </div>
          <div>
            <h1 className="text-xl font-black leading-tight tracking-tight text-tx sm:text-2xl">
              WarpSpeed{' '}
              <span className="bg-gradient-to-r from-cyan-300 to-orange-300 bg-clip-text text-transparent">
                Agent Dashboard
              </span>
            </h1>
            <p className="text-xs text-tx2">
              Multi-step agent orchestration &amp; observability control plane
            </p>
          </div>
          <span className="hidden rounded-full border border-orange-400/40 bg-orange-500/10 px-3 py-1 text-[11px] font-bold text-ember md:inline-flex">
            ★ Lightspeed India Warpspeed ’25
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setPaletteOpen(true)}
            aria-label="Open command palette — ⌘K Commands"
            className="rounded-full border border-edge bg-panel px-3 py-2 text-xs font-semibold text-tx2 transition hover:border-tx3 hover:text-tx"
          >
            ⌘K Commands
          </button>
          <button
            onClick={toggleTheme}
            aria-label={theme === 'dark' ? 'Toggle color theme: ☀ Light' : 'Toggle color theme: ☾ Dark'}
            aria-pressed={theme === 'light'}
            className="rounded-full border border-edge bg-panel px-3 py-2 text-xs font-semibold text-tx2 transition hover:border-tx3 hover:text-tx"
          >
            {theme === 'dark' ? '☀ Light' : '☾ Dark'}
          </button>
          <div
            className="flex overflow-hidden rounded-full border border-edge bg-panel p-1"
            role="group"
            aria-label="Data mode"
          >
            <button
              onClick={() => {
                setMode('demo');
                setNotice(null);
              }}
              className={`rounded-full px-3 py-1.5 text-xs font-bold transition ${mode === 'demo' ? 'bg-cyan-500 text-slate-950' : 'text-tx hover:text-tx'}`}
            >
              ◈ Demo Mode
            </button>
            <button
              onClick={() => {
                setMode('live');
                setNotice(null);
              }}
              className={`rounded-full px-3 py-1.5 text-xs font-bold transition ${mode === 'live' ? 'bg-orange-500 text-slate-950' : 'text-tx hover:text-tx'}`}
            >
              ● Live API
            </button>
          </div>
          <button
            onClick={rerun}
            disabled={running && runStatus !== 'awaiting approval'}
            className="rounded-full bg-gradient-to-r from-cyan-500 to-sky-500 px-4 py-2 text-sm font-extrabold text-slate-950 shadow-glow transition hover:brightness-110 disabled:opacity-50"
          >
            {running ? '◉ Running…' : '▶ Run workflow'}
          </button>
          {mode === 'live' && running && (
            <button
              onClick={() => void cancelLiveRun()}
              className="rounded-full border border-red-500/50 bg-red-500/10 px-3 py-2 text-sm font-semibold text-bad transition hover:bg-red-500/20"
            >
              ■ Cancel run
            </button>
          )}
          <button
            onClick={() => reset(workflow)}
            className="rounded-full border border-edge bg-panel px-3 py-2 text-sm font-semibold text-tx transition hover:border-tx3"
          >
            Reset
          </button>
        </div>
      </header>

      <p className="mt-3 max-w-3xl text-[13px] leading-relaxed text-tx2">{workflow.description}</p>
      <div className="mt-1 flex flex-wrap items-center gap-3">
        {mode === 'demo' && (
          <p className="text-xs text-cyber">
            Demo Mode: realistic simulated traces — no API keys, no backend required. Flip to{' '}
            <strong>Live API</strong> to stream real runs from FastAPI over SSE.
          </p>
        )}
        <span className="ml-auto hidden text-xs text-tx2 lg:block">
          Sequential ≈ <strong className="text-tx">{(sequentialMs / 1000).toFixed(1)}s</strong> · Parallel
          critical path ≈ <strong className="text-mint">{(parallelFloor / 1000).toFixed(1)}s</strong> ·
          speedup{' '}
          <strong className="text-mint">{(sequentialMs / Math.max(1, parallelFloor)).toFixed(2)}×</strong>
        </span>
      </div>
      {notice && (
        <div
          className="mt-3 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-[13px] text-warn"
          role="alert"
        >
          {notice}
        </div>
      )}

      {stream.sseDown && mode === 'live' && (
        <div
          className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-[13px] text-warn"
          role="alert"
        >
          <span>
            <strong>SSE disconnected.</strong> The browser auto-reconnects and resends{' '}
            <span className="font-mono">Last-Event-ID</span> — missed events replay exactly once. If this
            persists, check the backend.
          </span>
          <button
            onClick={() => {
              if (liveRunId.current) stream.connect(liveRunId.current, { apiKey: LIVE_API_KEY });
            }}
            className="rounded-full bg-warn px-3 py-1 text-xs font-bold text-white dark:text-slate-950"
          >
            Reconnect now
          </button>
        </div>
      )}

      {needsResume && mode === 'live' && (
        <div
          className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-cyber/40 bg-cyber/10 px-4 py-2.5 text-[13px] text-cyber"
          role="alert"
        >
          <span>
            <strong>Decision stored.</strong> The backend restarted mid-run; your gate decision is
            audit-logged. Resume to replay checkpoints (completed steps are not re-executed or re-charged).
          </span>
          <button
            onClick={() => void resumeLiveRun()}
            className="rounded-full bg-cyber px-3 py-1 text-xs font-bold text-slate-950"
          >
            Resume from checkpoint
          </button>
        </div>
      )}

      <div className="mt-4 grid items-start gap-4 xl:grid-cols-[260px_minmax(0,1fr)_330px]">
        <LeftRail
          workflows={DEMO_WORKFLOWS}
          activeWorkflowId={workflow.id}
          onChooseWorkflow={chooseWorkflow}
          history={railHistory}
          onSelectRun={onSelectRailRun}
          onRefreshHistory={() => void refreshHistory()}
          isLive={mode === 'live'}
        />

        <main className="space-y-4" aria-label="Run canvas">
          {!booted && (
            <div
              aria-busy="true"
              aria-label="Loading dashboard"
              className="grid grid-cols-2 gap-3 lg:grid-cols-5"
            >
              {[0, 1, 2, 3, 4].map((i) => (
                <div
                  key={i}
                  className="h-[104px] animate-pulse rounded-2xl border border-edge bg-panel2/70"
                />
              ))}
            </div>
          )}
          {workflow.steps.length === 0 && (
            <div
              className="rounded-2xl border border-edge bg-panel p-8 text-center text-sm text-tx2"
              role="status"
            >
              This workflow has no steps yet — pick another scenario in the left rail.
            </div>
          )}
          <AgentMetricsBar states={states} runStatus={runStatus} wallMs={wallMs} />
          <WorkflowDAGView states={states} selectedId={selectedId} onSelect={setSelectedId} />
          <ExecutionTraceLog
            states={states}
            events={events}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        </main>

        <InspectorPanel states={states} selectedId={selectedId} />
      </div>

      <footer className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-edge pt-4 text-xs text-tx2">
        <span>
          Built for <strong className="text-tx">Lightspeed India Warpspeed ’25</strong> · FastAPI DAG engine
          (topological parallel scheduler · checkpoint/resume · cost tracking · SSE) + React telemetry UI
        </span>
        <span className="font-mono">
          backend: uvicorn backend.main:app --port 8000 · frontend: npm run dev
        </span>
      </footer>

      <ApprovalGateModal
        gate={gateState}
        expiresAt={gateInfo?.expiresAt ?? null}
        onApprove={() => void handleApprove(true)}
        onReject={() => void handleApprove(false)}
        onExpire={handleGateExpire}
      />
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} actions={paletteActions} />
      <Toasts toasts={toasts} dismiss={dismissToast} />
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <Dashboard />
    </ErrorBoundary>
  );
}
