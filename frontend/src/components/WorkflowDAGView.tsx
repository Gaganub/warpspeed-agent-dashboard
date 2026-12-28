import { useMemo } from 'react';
import type { StepState, StepStatus } from '../types';
import { fmtInt } from '../types';
import { stepsByLevel } from '../data/demoTraces';

interface Props {
  states: StepState[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const NODE_W = 214;
const NODE_H = 74;
const GAP_X = 84;
const GAP_Y = 20;

const STATUS_STYLE: Record<
  StepStatus,
  { stroke: string; fill: string; text: string; badge: string; label: string }
> = {
  pending: { stroke: '#334155', fill: '#0f1a2e', text: '#94a3b8', badge: '#334155', label: 'PENDING' },
  running: { stroke: '#22d3ee', fill: '#082f3a', text: '#a5f3fc', badge: '#0891b2', label: 'RUNNING' },
  completed: { stroke: '#22c55e', fill: '#052e16', text: '#bbf7d0', badge: '#15803d', label: 'COMPLETED' },
  failed: { stroke: '#ef4444', fill: '#450a0a', text: '#fecaca', badge: '#b91c1c', label: 'FAILED' },
  skipped: { stroke: '#64748b', fill: '#1e293b', text: '#94a3b8', badge: '#475569', label: 'SKIPPED' },
  awaiting_approval: {
    stroke: '#f59e0b',
    fill: '#451a03',
    text: '#fde68a',
    badge: '#b45309',
    label: 'APPROVAL GATE',
  },
  rejected: { stroke: '#f97316', fill: '#431407', text: '#fed7aa', badge: '#c2410c', label: 'REJECTED' },
  cancelled: { stroke: '#a855f7', fill: '#3b0764', text: '#e9d5ff', badge: '#7e22ce', label: 'CANCELLED' },
};

export default function WorkflowDAGView({ states, selectedId, onSelect }: Props) {
  const steps = states.map((s) => s.step);
  const levels = useMemo(() => stepsByLevel(steps), [steps]);
  const byId = new Map(states.map((s) => [s.step.id, s]));

  const maxRows = Math.max(1, ...levels.map((l) => l.length));
  const width = levels.length * (NODE_W + GAP_X) + 24;
  const height = maxRows * (NODE_H + GAP_Y) + 24;

  const pos = new Map<string, { x: number; y: number }>();
  levels.forEach((level, li) => {
    const topPad = ((maxRows - level.length) * (NODE_H + GAP_Y)) / 2;
    level.forEach((step, ri) => {
      pos.set(step.id, {
        x: 12 + li * (NODE_W + GAP_X),
        y: 12 + topPad + ri * (NODE_H + GAP_Y),
      });
    });
  });

  return (
    <section
      className="overflow-hidden rounded-2xl border border-edge bg-panel/90 shadow-card"
      aria-label="Workflow DAG"
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-edge px-4 py-3">
        <div>
          <h2 className="text-sm font-bold tracking-wide text-slate-100">
            Workflow DAG — live execution graph
          </h2>
          <p className="text-xs text-slate-400">
            Topological levels run in parallel · click or Tab+Enter a node to inspect its trace (←/→ move
            between nodes)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[10px] font-semibold">
          {(
            ['completed', 'running', 'awaiting_approval', 'pending', 'failed', 'skipped'] as StepStatus[]
          ).map((st) => (
            <span
              key={st}
              className="inline-flex items-center gap-1.5 rounded-full border border-edge bg-panel2 px-2 py-1 text-slate-200"
            >
              <span className="h-2 w-2 rounded-full" style={{ background: STATUS_STYLE[st].stroke }} />
              {STATUS_STYLE[st].label}
            </span>
          ))}
        </div>
      </header>

      <div
        tabIndex={0}
        aria-label="Workflow graph (scrollable)"
        className="overflow-x-auto bg-[radial-gradient(rgba(148,163,184,0.13)_1px,transparent_1px)] [background-size:22px_22px]"
      >
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-auto min-w-[720px] w-full"
          role="group"
          aria-label="Agent workflow graph"
        >
          <defs>
            <marker
              id="arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b" />
            </marker>
          </defs>

          {/* edges */}
          {states.flatMap((s) =>
            s.step.depends_on.map((dep) => {
              const a = pos.get(dep);
              const b = pos.get(s.step.id);
              if (!a || !b) return null;
              const x1 = a.x + NODE_W,
                y1 = a.y + NODE_H / 2;
              const x2 = b.x,
                y2 = b.y + NODE_H / 2;
              const mx = (x1 + x2) / 2;
              const live = s.status === 'running' || s.status === 'awaiting_approval';
              const done = byId.get(dep)?.status === 'completed';
              return (
                <path
                  key={`${dep}->${s.step.id}`}
                  d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2 - 4} ${y2}`}
                  fill="none"
                  stroke={live ? '#22d3ee' : done ? '#22c55e' : '#475569'}
                  strokeWidth={live ? 2.4 : 1.6}
                  markerEnd="url(#arrow)"
                  className={live ? 'edge-live' : undefined}
                  opacity={done || live ? 1 : 0.65}
                />
              );
            }),
          )}

          {/* nodes */}
          {states.map((s) => {
            const p = pos.get(s.step.id)!;
            const st = STATUS_STYLE[s.status];
            const selected = selectedId === s.step.id;
            const tokens = s.step.approx_input_tokens + s.step.approx_output_tokens;
            return (
              <g
                key={s.step.id}
                transform={`translate(${p.x},${p.y})`}
                onClick={() => onSelect(s.step.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelect(s.step.id);
                  } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                    e.preventDefault();
                    const nodes = Array.from(
                      e.currentTarget.ownerSVGElement?.querySelectorAll('[data-step-id]') ?? [],
                    );
                    const idx = nodes.indexOf(e.currentTarget);
                    const next = nodes[idx + (e.key === 'ArrowRight' ? 1 : -1)] as SVGGElement | undefined;
                    next?.focus();
                  }
                }}
                tabIndex={0}
                data-step-id={s.step.id}
                className="cursor-pointer outline-none"
                role="button"
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={14}
                  fill={st.fill}
                  stroke={selected ? '#22d3ee' : st.stroke}
                  strokeWidth={selected ? 3 : 1.8}
                  className={s.status === 'running' ? 'node-running' : undefined}
                />
                <rect width={NODE_W} height={NODE_H} rx={14} fill="none" stroke="rgba(255,255,255,0.06)" />
                {/* status dot */}
                <circle cx={16} cy={18} r={5} fill={st.stroke} />
                <text
                  x={28}
                  y={22}
                  fill={st.text}
                  fontSize={12.5}
                  fontWeight={700}
                  fontFamily="Inter, sans-serif"
                >
                  {s.step.agent.length > 22 ? `${s.step.agent.slice(0, 21)}…` : s.step.agent}
                </text>
                {s.step.requires_approval && (
                  <g transform={`translate(${NODE_W - 26},8)`} aria-label="requires approval">
                    <rect x={1} y={7} width={14} height={11} rx={2.5} fill="#f59e0b" />
                    <path d="M4 7 V5 a4 4 0 0 1 8 0 V7" fill="none" stroke="#f59e0b" strokeWidth={2} />
                    <circle cx={8} cy={12.5} r={1.8} fill="#451a03" />
                  </g>
                )}
                <text x={14} y={44} fill="#e2e8f0" fontSize={11} fontFamily="JetBrains Mono, monospace">
                  {s.step.id} · {s.step.model}
                </text>
                <text x={14} y={62} fill="#94a3b8" fontSize={10.5} fontFamily="JetBrains Mono, monospace">
                  {s.latency_ms ? `${fmtInt(s.latency_ms)}ms` : `${fmtInt(s.step.latency_ms)}ms`} ·{' '}
                  {fmtInt(tokens)} tok
                </text>
                <text
                  x={NODE_W - 14}
                  y={62}
                  textAnchor="end"
                  fontSize={9.5}
                  fontWeight={700}
                  fill={st.text}
                  fontFamily="Inter, sans-serif"
                >
                  {st.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      <footer className="flex flex-wrap gap-x-5 gap-y-1 border-t border-edge px-4 py-2.5 text-[11px] text-slate-400">
        <span>
          <strong className="text-amber-400">Amber lock</strong> = human-in-the-loop approval gate
        </span>
        <span>
          Parallel level: <strong className="text-slate-200">Market · Finance · Technical</strong> run
          concurrently
        </span>
        <span>Checkpointed after every step — resume replays from failure</span>
      </footer>
    </section>
  );
}
