import type { StepState } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  states: StepState[];
  runStatus: string;
  wallMs?: number;
}

export default function AgentMetricsBar({ states, runStatus, wallMs }: Props) {
  const total = states.length || 1;
  const completed = states.filter((s) => s.status === 'completed').length;
  const terminal = states.filter((s) => ['completed', 'failed', 'rejected'].includes(s.status)).length;
  const failed = states.filter((s) => s.status === 'failed' || s.status === 'rejected').length;
  const successRate = terminal ? Math.round((completed / terminal) * 100) : 0;

  const doneStates = states.filter((s) => s.status === 'completed' && s.latency_ms);
  const avgLatency = doneStates.length
    ? Math.round(doneStates.reduce((a, s) => a + (s.latency_ms ?? 0), 0) / doneStates.length)
    : 0;

  // Honest accounting (AUDIT G17): tokens/cost count *completed* steps only —
  // pending steps have spent nothing yet, running steps have not committed.
  const tokens = states
    .filter((s) => s.status === 'completed')
    .reduce((a, s) => a + (s.tokens ?? s.step.approx_input_tokens + s.step.approx_output_tokens), 0);
  const cost = states
    .filter((s) => s.status === 'completed')
    .reduce((a, s) => a + (s.usd ?? stepCostUsd(s.step)), 0);
  const projectedCost = states.reduce((a, s) => a + stepCostUsd(s.step), 0);

  const cards = [
    {
      label: 'Success rate',
      value: terminal ? `${successRate}%` : '—',
      sub: `${completed}/${total} steps completed`,
      accent: 'text-emerald-400',
      bar: successRate,
      barColor: 'bg-emerald-400',
    },
    {
      label: 'Avg step latency',
      value: avgLatency ? `${fmtInt(avgLatency)} ms` : '—',
      sub: wallMs ? `wall clock ${(wallMs / 1000).toFixed(1)}s (parallel)` : 'critical path in ms',
      accent: 'text-cyan-300',
      bar: Math.min(100, avgLatency / 30),
      barColor: 'bg-cyan-400',
    },
    {
      label: 'Cost / run',
      value: fmtUsd(cost || projectedCost),
      sub: cost ? 'accrued this run' : 'projected at list prices',
      accent: 'text-orange-300',
      bar: Math.min(100, (cost || projectedCost) * 400),
      barColor: 'bg-orange-400',
    },
    {
      label: 'Tokens processed',
      value: tokens ? fmtInt(tokens) : '—',
      sub: 'completed steps only (input + output)',
      accent: 'text-violet-300',
      bar: Math.min(100, tokens / 300),
      barColor: 'bg-violet-400',
    },
    {
      label: 'Run status',
      value: runStatus,
      sub: failed ? `${failed} step(s) need attention` : `${terminal} of ${total} steps terminal`,
      accent:
        runStatus === 'completed'
          ? 'text-emerald-400'
          : runStatus === 'awaiting approval'
            ? 'text-amber-300'
            : 'text-slate-200',
      bar: (terminal / total) * 100,
      barColor: 'bg-slate-300',
    },
  ];

  return (
    <section aria-label="Agent metrics" className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      {cards.map((c) => (
        <div
          key={c.label}
          className="rounded-2xl border border-edge bg-panel/90 px-4 py-3 shadow-card backdrop-blur"
        >
          <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">
            {c.label}
          </div>
          <div className={`mt-1.5 text-2xl font-extrabold tabular-nums ${c.accent}`}>{c.value}</div>
          <div className="mt-0.5 truncate text-xs text-slate-400">{c.sub}</div>
          <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full rounded-full ${c.barColor} transition-all duration-500`}
              style={{ width: `${Math.max(2, Math.min(100, c.bar || 0))}%` }}
            />
          </div>
        </div>
      ))}
    </section>
  );
}
