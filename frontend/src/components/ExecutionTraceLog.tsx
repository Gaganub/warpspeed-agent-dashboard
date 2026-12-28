import type { StepState, TraceEvent } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  states: StepState[];
  events: TraceEvent[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const STATUS_CHIP: Record<string, string> = {
  pending: 'bg-slate-700/60 text-slate-200',
  running: 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40',
  completed: 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30',
  failed: 'bg-red-500/15 text-red-300 border border-red-500/40',
  skipped: 'bg-slate-600/40 text-slate-200',
  awaiting_approval: 'bg-amber-500/20 text-amber-300 border border-amber-500/40',
  rejected: 'bg-orange-500/20 text-orange-300 border border-orange-500/40',
  cancelled: 'bg-purple-500/20 text-purple-300 border border-purple-500/40',
};

function eventLine(e: TraceEvent): { text: string; cls: string } {
  const t = e.ts ? new Date(e.ts).toLocaleTimeString('en-GB', { hour12: false }) : '';
  const sid = e.step_id ?? '';
  switch (e.type) {
    case 'run_started':
      return { text: `${t}  run_started — ${e.message ?? 'workflow dispatched'}`, cls: 'text-cyan-300' };
    case 'step_started':
      return {
        text: `${t}  ▶ ${sid} started (${e.agent ?? ''}) attempt ${e.attempts ?? 1}`,
        cls: 'text-slate-200',
      };
    case 'step_completed':
      return {
        text: `${t}  ✓ ${sid} completed in ${e.latency_ms}ms · ${fmtInt(e.tokens ?? 0)} tok · attempt ${e.attempts ?? 1}`,
        cls: 'text-emerald-300',
      };
    case 'step_failed':
      return { text: `${t}  ✗ ${sid} FAILED: ${e.error ?? 'error'}`, cls: 'text-red-300' };
    case 'step_retry':
      return { text: `${t}  ↻ ${sid} retry ${e.attempts ?? ''}: ${e.error ?? ''}`, cls: 'text-amber-300' };
    case 'approval_required':
      return {
        text: `${t}  ⛔ ${sid} APPROVAL REQUIRED — run paused at human gate`,
        cls: 'text-amber-300 font-semibold',
      };
    case 'approval_granted':
      return { text: `${t}  ✓ ${sid} approved by operator — resuming`, cls: 'text-emerald-300' };
    case 'approval_applied':
      return {
        text: `${t}  ✓ gate ${e.decision ?? ''} on ${sid} by ${e.actor ?? 'operator'} (audited)`,
        cls: 'text-emerald-300 font-semibold',
      };
    case 'approval_expired':
      return { text: `${t}  ⌛ ${sid} gate EXPIRED — auto-rejected`, cls: 'text-amber-300 font-semibold' };
    case 'resync_required':
      return { text: `${t}  ↻ stream resync — refetching missed events`, cls: 'text-violet-300' };
    case 'step_cancelled':
      return { text: `${t}  ⊘ ${sid} cancelled (run teardown)`, cls: 'text-slate-400' };
    case 'step_rejected':
      return { text: `${t}  ✗ ${sid} rejected by operator — downstream skipped`, cls: 'text-orange-300' };
    case 'step_skipped':
      return { text: `${t}  ⊘ ${sid} skipped (upstream failed/rejected)`, cls: 'text-slate-400' };
    case 'step_checkpoint_replayed':
      return { text: `${t}  ↩ ${sid} replayed from checkpoint (no re-execution)`, cls: 'text-violet-300' };
    case 'run_completed':
      return {
        text: `${t}  ■ run_completed${e.message ? ` — ${e.message}` : ''}`,
        cls: 'text-cyan-300 font-semibold',
      };
    default:
      return { text: `${t}  ${e.type} ${sid}`, cls: 'text-slate-400' };
  }
}

export default function ExecutionTraceLog({ states, events, selectedId, onSelect }: Props) {
  const selected = states.find((s) => s.step.id === selectedId) ?? states[0];

  return (
    <section className="grid gap-3 xl:grid-cols-[1.55fr_1fr]" aria-label="Execution trace">
      {/* Step table */}
      <div className="overflow-hidden rounded-2xl border border-edge bg-panel/90 shadow-card">
        <header className="border-b border-edge px-4 py-3">
          <h2 className="text-sm font-bold text-slate-100">
            Execution trace — step latency, tokens &amp; cost
          </h2>
          <p className="text-xs text-slate-400">
            Live drawer: every step, attempt and checkpoint. Click a row to inspect its JSON payload.
          </p>
        </header>
        <div className="overflow-x-auto" tabIndex={0} aria-label="Step trace table (scrollable)">
          <table className="w-full min-w-[640px] text-left text-[13px]">
            <thead>
              <tr className="border-b border-edge text-[11px] uppercase tracking-wider text-slate-400">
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
                      <div className="font-semibold text-slate-100">
                        {s.step.agent}{' '}
                        {s.step.requires_approval && (
                          <span
                            className="ml-1 rounded bg-amber-500/20 px-1.5 py-0.5 align-middle text-[10px] font-bold text-amber-300"
                            title="Approval gate"
                          >
                            GATE
                          </span>
                        )}
                      </div>
                      <div className="max-w-[300px] truncate font-mono text-[11px] text-slate-400">
                        {s.step.id} · {s.step.task}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-xs text-slate-200">{s.step.model}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-200">
                      {s.latency_ms ? `${fmtInt(s.latency_ms)} ms` : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-200">
                      {tok ? fmtInt(tok) : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-200">
                      {s.status === 'completed' ? fmtUsd(s.usd ?? stepCostUsd(s.step)) : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-center tabular-nums text-slate-200">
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
          <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" /> Live event stream (SSE)
          </div>
          <div
            tabIndex={0}
            className="h-[118px] overflow-y-auto rounded-xl bg-black/40 p-3 font-mono text-[11.5px] leading-relaxed"
            aria-live="polite"
          >
            {events.length === 0 && (
              <div className="text-slate-400">Awaiting run… press “Run Demo” to stream step events.</div>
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
          className="rounded-2xl border border-edge bg-panel/90 p-4 shadow-card"
          aria-label="Step inspector"
        >
          <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">
            Trace inspector
          </div>
          <h3 className="mt-1 text-base font-bold text-slate-50">{selected.step.agent}</h3>
          <p className="mt-1 text-[13px] leading-snug text-slate-400">{selected.step.task}</p>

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
                <dt className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">{k}</dt>
                <dd className="mt-0.5 truncate text-sm font-bold tabular-nums text-slate-100">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-1.5 text-[10px] text-slate-400">
            *declared step latency budget; live runs report measured wall time.
          </p>

          <div className="mt-4">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Structured output payload
            </div>
            <pre
              tabIndex={0}
              className="max-h-[220px] overflow-auto rounded-xl bg-black/50 p-3 font-mono text-[11px] leading-relaxed text-cyan-100/90"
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
