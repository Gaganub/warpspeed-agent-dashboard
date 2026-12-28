import { useEffect, useRef, useState } from 'react';
import type { StepState } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  gate: StepState | null;
  /** Epoch seconds when the gate expires (backend `expires_at`); null = never. */
  expiresAt?: number | null;
  onApprove: () => void;
  onReject: () => void;
  onExpire?: () => void;
}

export default function ApprovalGateModal({ gate, expiresAt, onApprove, onReject, onExpire }: Props) {
  const approveRef = useRef<HTMLButtonElement>(null);
  const expiredRef = useRef(false);
  const [nowS, setNowS] = useState(() => Date.now() / 1000);

  const remaining = expiresAt ? Math.max(0, expiresAt - nowS) : null;
  const expired = remaining !== null && remaining <= 0;

  useEffect(() => {
    if (!gate) return;
    expiredRef.current = false;
    approveRef.current?.focus();
    const tick = setInterval(() => setNowS(Date.now() / 1000), 250);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onReject(); // dismissing a safety gate is an explicit reject, never an implicit approve
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      clearInterval(tick);
      document.removeEventListener('keydown', onKey);
    };
  }, [gate, onReject]);

  useEffect(() => {
    if (gate && expired && !expiredRef.current) {
      expiredRef.current = true;
      onExpire?.();
    }
  }, [gate, expired, onExpire]);

  if (!gate) return null;
  const s = gate.step;
  const tokens = s.approx_input_tokens + s.approx_output_tokens;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Human approval gate"
      aria-describedby="gate-desc"
    >
      <div className="fade-up w-full max-w-lg overflow-hidden rounded-3xl border border-warn/50 bg-panel shadow-glow">
        <header className="border-b border-edge bg-amber-500/10 px-6 py-4">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-amber-500/25">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="4" y="10" width="16" height="11" rx="3" fill="rgb(var(--ws-warn))" />
                <path
                  d="M8 10V7a4 4 0 0 1 8 0v3"
                  stroke="rgb(var(--ws-warn))"
                  strokeWidth="2.4"
                  fill="none"
                />
                <circle cx="12" cy="15.5" r="2" fill="rgb(var(--ws-panel))" />
              </svg>
            </span>
            <div>
              <h2 className="text-lg font-extrabold text-warn">Human-in-the-Loop Approval Gate</h2>
              <p id="gate-desc" className="text-xs text-warn/70">
                Run paused — this high-risk step needs operator sign-off before it executes.
                {remaining !== null && !expired && (
                  <>
                    {' '}
                    Expires in <strong data-testid="gate-countdown">{Math.ceil(remaining)}s</strong>{' '}
                    (auto-reject).
                  </>
                )}
                {expired && (
                  <>
                    {' '}
                    <strong>This gate has expired and was auto-rejected.</strong>
                  </>
                )}
              </p>
            </div>
          </div>
        </header>

        <div className="px-6 py-4">
          <div className="text-sm font-bold text-tx">
            {s.agent}{' '}
            <span className="font-mono text-xs font-normal text-tx2">
              · {s.id} · {s.model}
            </span>
          </div>
          <p className="mt-1 text-sm text-tx">{s.task}</p>

          <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-tx2">Est. tokens</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-tx">{fmtInt(tokens)}</dd>
            </div>
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-tx2">Est. cost</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-tx">{fmtUsd(stepCostUsd(s))}</dd>
            </div>
            <div className="rounded-xl border border-edge bg-panel2 py-2.5">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-tx2">Latency</dt>
              <dd className="mt-0.5 font-bold tabular-nums text-tx">{fmtInt(s.latency_ms)} ms</dd>
            </div>
          </dl>

          <div className="mt-4">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-tx2">
              Gate payload (SSE event)
            </div>
            <pre
              tabIndex={0}
              className="overflow-auto rounded-xl bg-black/50 p-3 font-mono text-[11px] leading-relaxed text-amber-100/90"
            >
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
          <p className="mt-3 text-xs leading-relaxed text-tx2">
            Safety trade-off: the gate costs a human round-trip on one step, but prevents an uncapped agent
            from executing high-blast-radius actions (external sends, financial commits) unattended. Decisions
            require the step’s single-use token and are written to the audit log. Esc = reject.
          </p>
        </div>

        <footer className="flex gap-3 border-t border-edge bg-black/20 px-6 py-4">
          <button
            onClick={onReject}
            disabled={expired}
            className="flex-1 rounded-xl border border-red-500/50 bg-red-500/10 px-4 py-3 text-sm font-bold text-red-200 transition hover:bg-red-500/20 disabled:opacity-40"
          >
            ✕ Reject step
          </button>
          <button
            ref={approveRef}
            onClick={onApprove}
            disabled={expired}
            className="flex-1 rounded-xl bg-gradient-to-r from-emerald-500 to-cyan-500 px-4 py-3 text-sm font-extrabold text-slate-950 shadow-glow transition hover:brightness-110 disabled:opacity-40"
          >
            {expired ? 'Gate expired' : '✓ Approve & continue'}
          </button>
        </footer>
      </div>
    </div>
  );
}
