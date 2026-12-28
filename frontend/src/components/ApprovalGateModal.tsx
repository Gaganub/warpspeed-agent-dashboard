import type { StepState } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  gate: StepState | null;
  onApprove: () => void;
  onReject: () => void;
}

export default function ApprovalGateModal({ gate, onApprove, onReject }: Props) {
  if (!gate) return null;
  const s = gate.step;
  const tokens = s.approx_input_tokens + s.approx_output_tokens;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm" role="dialog" aria-modal="true" aria-label="Human approval gate">
      <div className="fade-up w-full max-w-lg overflow-hidden rounded-3xl border border-amber-500/50 bg-panel shadow-glow">
        <header className="border-b border-edge bg-amber-500/10 px-6 py-4">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-amber-500/25">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="4" y="10" width="16" height="11" rx="3" fill="#fbbf24"/><path d="M8 10V7a4 4 0 0 1 8 0v3" stroke="#fbbf24" strokeWidth="2.4" fill="none"/><circle cx="12" cy="15.5" r="2" fill="#451a03"/></svg>
            </span>
            <div>
              <h2 className="text-lg font-extrabold text-amber-200">Human-in-the-Loop Approval Gate</h2>
              <p className="text-xs text-amber-100/70">Run paused — this high-risk step needs operator sign-off before it executes.</p>
            </div>
          </div>
        </header>

        <div className="px-6 py-4">
          <div className="text-sm font-bold text-slate-50">{s.agent} <span className="font-mono text-xs font-normal text-slate-400">· {s.id} · {s.model}</span></div>
          <p className="mt-1 text-sm text-slate-300">{s.task}</p>

          <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Est. tokens</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-slate-100">{fmtInt(tokens)}</dd>
            </div>
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Est. cost</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-slate-100">{fmtUsd(stepCostUsd(s))}</dd>
            </div>
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Latency</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-slate-100">{fmtInt(s.latency_ms)} ms</dd>
            </div>
          </dl>

          <div className="mt-4">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Gate payload (SSE event)</div>
            <pre className="overflow-auto rounded-xl bg-black/50 p-3 font-mono text-[11px] leading-relaxed text-amber-100/90">
              {JSON.stringify(
                {
                  type: 'approval_required',
                  step_id: s.id,
                  agent: s.agent,
                  model: s.model,
                  task: s.task,
                  depends_on: s.depends_on,
                  est_tokens: tokens,
                  est_usd: Number(stepCostUsd(s).toFixed(6)),
                  policy: 'requires_approval = true',
                },
                null,
                2,
              )}
            </pre>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-slate-500">
            Safety trade-off: the gate costs a human round-trip on one step, but prevents an uncapped
            agent from executing high-blast-radius actions (external sends, financial commits) unattended.
          </p>
        </div>

        <footer className="flex gap-3 border-t border-edge bg-black/20 px-6 py-4">
          <button
            onClick={onReject}
            className="flex-1 rounded-xl border border-red-500/50 bg-red-500/10 px-4 py-3 text-sm font-bold text-red-200 transition hover:bg-red-500/20"
          >
            ✕ Reject step
          </button>
          <button
            onClick={onApprove}
            className="flex-1 rounded-xl bg-gradient-to-r from-emerald-500 to-cyan-500 px-4 py-3 text-sm font-extrabold text-slate-950 shadow-glow transition hover:brightness-110"
          >
            ✓ Approve &amp; continue
          </button>
        </footer>
      </div>
    </div>
  );
}
