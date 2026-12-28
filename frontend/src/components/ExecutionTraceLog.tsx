import { useEffect, useRef } from 'react';
import type { StepState, TraceEvent } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  states: StepState[];
  events: TraceEvent[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const STATUS_CHIP: Record<string, string> = {
  pending: 'bg-panel2 text-tx2 border border-edge',
  running: 'bg-cyan-500/20 text-cyber border border-cyan-500/40',
  completed: 'bg-emerald-500/15 text-mint border border-emerald-500/30',
  failed: 'bg-red-500/15 text-bad border border-red-500/40',
  skipped: 'bg-panel2 text-tx3 border border-edge',
  awaiting_approval: 'bg-amber-500/20 text-warn border border-amber-500/40',
  rejected: 'bg-orange-500/20 text-ember border border-orange-500/40',
  cancelled: 'bg-purple-500/20 text-royal border border-purple-500/40',
};

function eventLine(e: TraceEvent): { text: string; cls: string } {
  const t = e.ts ? new Date(e.ts).toLocaleTimeString('en-GB', { hour12: false }) : '';
  const sid = e.step_id ?? '';
  switch (e.type) {
    case 'run_started':
      return { text: `${t}  run_started — ${e.message ?? 'workflow dispatched'}`, cls: 'text-cyber' };
    case 'step_started':
      return {
        text: `${t}  ▶ ${sid} started (${e.agent ?? ''}) attempt ${e.attempts ?? 1}`,
        cls: 'text-tx',
      };
    case 'step_completed':
      return {
        text: `${t}  ✓ ${sid} completed in ${e.latency_ms}ms · ${fmtInt(e.tokens ?? 0)} tok · attempt ${e.attempts ?? 1}`,
        cls: 'text-mint',
      };
    case 'step_failed':
      return { text: `${t}  ✗ ${sid} FAILED: ${e.error ?? 'error'}`, cls: 'text-bad' };
    case 'step_retry':
      return { text: `${t}  ↻ ${sid} retry ${e.attempts ?? ''}: ${e.error ?? ''}`, cls: 'text-warn' };
    case 'approval_required':
      return {
        text: `${t}  ⛔ ${sid} APPROVAL REQUIRED — run paused at human gate`,
        cls: 'text-warn font-semibold',
      };
    case 'approval_granted':
      return { text: `${t}  ✓ ${sid} approved by operator — resuming`, cls: 'text-mint' };
    case 'approval_applied':
      return {
        text: `${t}  ✓ gate ${e.decision ?? ''} on ${sid} by ${e.actor ?? 'operator'} (audited)`,
        cls: 'text-mint font-semibold',
      };
    case 'approval_expired':
      return { text: `${t}  ⌛ ${sid} gate EXPIRED — auto-rejected`, cls: 'text-warn font-semibold' };
    case 'resync_required':
      return { text: `${t}  ↻ stream resync — refetching missed events`, cls: 'text-royal' };
    case 'step_cancelled':
      return { text: `${t}  ⊘ ${sid} cancelled (run teardown)`, cls: 'text-tx2' };
    case 'step_rejected':
      return { text: `${t}  ✗ ${sid} rejected by operator — downstream skipped`, cls: 'text-ember' };
    case 'step_skipped':
      return { text: `${t}  ⊘ ${sid} skipped (upstream failed/rejected)`, cls: 'text-tx2' };
    case 'step_checkpoint_replayed':
      return { text: `${t}  ↩ ${sid} replayed from checkpoint (no re-execution)`, cls: 'text-royal' };
    case 'run_completed':
      return {
        text: `${t}  ■ run_completed${e.message ? ` — ${e.message}` : ''}`,
        cls: 'text-cyber font-semibold',
      };
    default:
      return { text: `${t}  ${e.type} ${sid}`, cls: 'text-tx2' };
  }
}

export default function ExecutionTraceLog({ states, events, selectedId, onSelect }: Props) {
  const streamRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = streamRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [events]);

  const selected = states.find((s) => s.step.id === selectedId) ?? states[0];

  return (
    <section className="grid gap-3 xl:grid-cols-[1.55fr_1fr]" aria-label="Execution trace">
      {/* Step table */}
      <div className="min-w-0 overflow-hidden rounded-2xl border border-edge bg-panel/90 shadow-card">
        <header className="border-b border-edge px-4 py-3">
          <h2 className="text-sm font-bold text-tx">Execution trace — step latency, tokens &amp; cost</h2>
          <p className="text-xs text-tx2">
            Live drawer: every step, attempt and checkpoint. Click a row to inspect its JSON payload.
          </p>
        </header>
        <div className="overflow-x-auto" tabIndex={0} aria-label="Step trace table (scrollable)">
          <table className="w-full min-w-[640px] text-left text-[13px]">
            <thead>
              <tr className="border-b border-edge text-[11px] uppercase tracking-wider text-tx2">
                <th className="px-4 py-2.5 font-semibold">Step / Agent</th>
                <th className="px-3 py-2.5 font-semibold">Model</th>
                <th className="px-3 py-2.5 text-right font-semibold">Latency</th>
                <th className="px-3 py-2.5 text-right font-semibold">Tokens</th>
                <th className="px-3 py-2.5 text-right font-semibold">Cost</th>
                <th className="px-3 py-2.5 text-center font-semibold">Tries</th>
                <th className="px-4 py-2.5 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody>
              {states.map((s) => {
                const tok =
                  s.status === 'completed' ? s.step.approx_input_tokens + s.step.approx_output_tokens : 0;
                const active = selectedId === s.step.id;
                return (
                  <tr
                    key={s.step.id}
                    onClick={() => onSelect(s.step.id)}
                    className={`cursor-pointer border-b border-edge/60 transition hover:bg-white/[0.03] ${active ? 'bg-cyan-500/[0.07]' : ''}`}
                  >
                    <td className="px-4 py-2.5">
                      <div className="font-semibold text-tx">
                        {s.step.agent}{' '}
                        {s.step.requires_approval && (
                          <span
                            className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 align-middle text-[10px] font-bold text-warn"
                            title="Approval gate"
                          >
                            GATE
                          </span>
                        )}
                      </div>
                      <div className="max-w-[300px] truncate font-mono text-[11px] text-tx2">
                        {s.step.id} · {s.step.task}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-xs text-tx">{s.step.model}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-tx">
                      {s.latency_ms ? `${fmtInt(s.latency_ms)} ms` : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-tx">{tok ? fmtInt(tok) : '—'}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-tx">
                      {s.status === 'completed' ? fmtUsd(s.usd ?? stepCostUsd(s.step)) : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-center tabular-nums text-tx">
                      {s.attempts ?? (s.status === 'completed' ? 1 : '—')}
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-1 text-[11px] font-bold ${STATUS_CHIP[s.status]}`}
                      >
                        {s.status.replace('_', ' ')}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* streaming log */}
        <div className="border-t border-edge px-4 py-3">
          <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-tx2">
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" /> Live event stream (SSE)
          </div>
          <div
            ref={streamRef}
            tabIndex={0}
            className="h-[118px] overflow-y-auto rounded-xl bg-panel2 p-3 font-mono text-[11.5px] leading-relaxed"
            aria-live="polite"
          >
            {events.length === 0 && (
              <div className="text-tx2">Awaiting run… press “Run Demo” to stream step events.</div>
            )}
            {events.map((e, i) => {
              const { text, cls } = eventLine(e);
              return (
                <div key={i} className={`slide-in whitespace-nowrap ${cls}`}>
                  {text}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Inspector */}
      {selected && (
        <aside
          className="min-w-0 rounded-2xl border border-edge bg-panel/90 p-4 shadow-card"
          aria-label="Selected step details"
        >
          <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-tx2">
            Trace inspector
          </div>
          <h3 className="mt-1 text-base font-bold text-tx">{selected.step.agent}</h3>
          <p className="mt-1 text-[13px] leading-snug text-tx2">{selected.step.task}</p>

          <dl className="mt-4 grid grid-cols-2 gap-2 text-center">
            {[
              [
                'Latency',
                selected.latency_ms
                  ? `${fmtInt(selected.latency_ms)} ms`
                  : `${fmtInt(selected.step.latency_ms)} ms*`,
              ],
              ['Tokens', `${fmtInt(selected.step.approx_input_tokens + selected.step.approx_output_tokens)}`],
              ['Est. cost', fmtUsd(stepCostUsd(selected.step))],
              ['Status', selected.status.replace('_', ' ')],
            ].map(([k, v]) => (
              <div key={k} className="rounded-xl border border-edge bg-panel2 px-2 py-2.5">
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-tx2">{k}</dt>
                <dd className="mt-0.5 truncate text-sm font-bold tabular-nums text-tx">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-1.5 text-[10px] text-tx2">
            *declared step latency budget; live runs report measured wall time.
          </p>

          <div className="mt-4">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-tx2">
              Structured output payload
            </div>
            <pre
              tabIndex={0}
              className="max-h-[220px] max-w-full overflow-auto rounded-xl bg-panel2 p-3 font-mono text-[11px] leading-relaxed text-tx"
            >
              {JSON.stringify(
                selected.output ?? {
                  step_id: selected.step.id,
                  agent: selected.step.agent,
                  model: selected.step.model,
                  depends_on: selected.step.depends_on,
                  input_tokens: selected.step.approx_input_tokens,
                  output_tokens: selected.step.approx_output_tokens,
                  status: selected.status,
                },
                null,
                2,
              )}
            </pre>
          </div>
          {selected.error && (
            <div className="mt-3 rounded-xl border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-200">
              {selected.error}
            </div>
          )}
        </aside>
      )}
    </section>
  );
}
