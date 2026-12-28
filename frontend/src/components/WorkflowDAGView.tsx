import { memo, useMemo } from 'react';
import {
  Background,
  BackgroundVariant,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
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

type StatusStyle = { label: string; colorVar: string; ring: string };
const STATUS_STYLE: Record<StepStatus, StatusStyle> = {
  pending: { label: 'PENDING', colorVar: '--ws-tx3', ring: 'border-edge' },
  running: { label: 'RUNNING', colorVar: '--ws-cyber', ring: 'border-cyber' },
  completed: { label: 'COMPLETED', colorVar: '--ws-ok', ring: 'border-ok' },
  failed: { label: 'FAILED', colorVar: '--ws-bad', ring: 'border-bad' },
  skipped: { label: 'SKIPPED', colorVar: '--ws-tx3', ring: 'border-edge' },
  awaiting_approval: { label: 'APPROVAL GATE', colorVar: '--ws-warn', ring: 'border-warn' },
  rejected: { label: 'REJECTED', colorVar: '--ws-ember', ring: 'border-ember' },
  cancelled: { label: 'CANCELLED', colorVar: '--ws-royal', ring: 'border-royal' },
};

type StepNodeData = {
  state: StepState;
  selected: boolean;
  onSelect: (id: string) => void;
  onNavigate: (current: HTMLElement, dir: 1 | -1) => void;
};
type StepFlowNode = Node<StepNodeData, 'step'>;

function focusSibling(current: HTMLElement, dir: 1 | -1) {
  const root = current.closest('[data-dag-root]');
  const nodes = Array.from(root?.querySelectorAll<HTMLElement>('[data-step-id]') ?? []);
  const idx = nodes.indexOf(current);
  nodes[idx + dir]?.focus();
}

const StepNode = memo(function StepNode({ data }: NodeProps<StepFlowNode>) {
  const { state, selected, onSelect, onNavigate } = data;
  const st = state.step;
  const style = STATUS_STYLE[state.status];
  const tokens = st.approx_input_tokens + st.approx_output_tokens;
  const latency = state.latency_ms ?? st.latency_ms;
  const attempts = state.attempts ?? 1;
  return (
    <button
      type="button"
      data-step-id={st.id}
      onClick={(e) => {
        e.stopPropagation();
        onSelect(st.id);
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          onSelect(st.id);
        } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          onNavigate(e.currentTarget, e.key === 'ArrowRight' ? 1 : -1);
        }
      }}
      className={`relative block cursor-pointer rounded-[14px] border-2 bg-panel2 px-3 py-2 text-left shadow-card outline-none transition focus-visible:ring-2 focus-visible:ring-cyber ${selected ? 'border-cyber' : style.ring} ${state.status === 'running' ? 'node-running' : ''}`}
      style={{ width: NODE_W, minHeight: NODE_H }}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} className="opacity-0" />
      <Handle type="source" position={Position.Right} isConnectable={false} className="opacity-0" />
      <span className="flex items-center gap-2">
        <span
          aria-hidden
          className="h-2.5 w-2.5 shrink-0 rounded-full"
          style={{ background: `rgb(var(${style.colorVar}))` }}
        />
        <span className="truncate text-[12.5px] font-bold text-tx">
          {st.agent.length > 22 ? `${st.agent.slice(0, 21)}…` : st.agent}
        </span>
        <span className="ml-auto flex items-center gap-1">
          {attempts > 1 && (
            <span className="rounded-full bg-warn/20 px-1.5 py-0.5 text-[9px] font-bold text-warn">
              retry ×{attempts}
            </span>
          )}
          {st.requires_approval && (
            <svg
              width="16"
              height="16"
              viewBox="0 0 16 16"
              aria-label="requires approval"
              role="img"
              className="text-warn"
            >
              <rect x="2.5" y="7" width="11" height="8" rx="2" fill="currentColor" opacity="0.9" />
              <path d="M5 7 V5 a3 3 0 0 1 6 0 V7" fill="none" stroke="currentColor" strokeWidth="1.8" />
              <circle cx="8" cy="11" r="1.4" fill="rgb(var(--ws-panel2))" />
            </svg>
          )}
        </span>
      </span>
      <span className="mt-1 block font-mono text-[11px] text-tx">
        {st.id} · {st.model}
      </span>
      <span className="mt-0.5 flex items-baseline justify-between font-mono text-[10.5px] text-tx2">
        <span>
          {fmtInt(latency)}ms · {fmtInt(tokens)} tok
        </span>
        <span className="font-sans text-[9.5px] font-bold" style={{ color: `rgb(var(${style.colorVar}))` }}>
          {style.label}
        </span>
      </span>
    </button>
  );
});

const nodeTypes = { step: StepNode };

export default function WorkflowDAGView({ states, selectedId, onSelect }: Props) {
  const steps = states.map((s) => s.step);
  const levels = useMemo(() => stepsByLevel(steps), [steps]);
  const byId = new Map(states.map((s) => [s.step.id, s]));

  const { nodes, edges } = useMemo(() => {
    const maxRows = Math.max(1, ...levels.map((l) => l.length));
    const pos = new Map<string, { x: number; y: number }>();
    levels.forEach((level, li) => {
      const topPad = ((maxRows - level.length) * (NODE_H + GAP_Y)) / 2;
      level.forEach((step, ri) => {
        pos.set(step.id, { x: 12 + li * (NODE_W + GAP_X), y: 12 + topPad + ri * (NODE_H + GAP_Y) });
      });
    });
    const flowNodes: StepFlowNode[] = states.map((s) => ({
      id: s.step.id,
      type: 'step',
      position: pos.get(s.step.id) ?? { x: 0, y: 0 },
      data: { state: s, selected: selectedId === s.step.id, onSelect, onNavigate: focusSibling },
      draggable: false,
      selectable: false,
      width: NODE_W,
      height: NODE_H,
      initialWidth: NODE_W,
      initialHeight: NODE_H,
    }));
    const flowEdges: Edge[] = states.flatMap((s) =>
      s.step.depends_on.map((dep) => {
        const live = s.status === 'running' || s.status === 'awaiting_approval';
        const done = byId.get(dep)?.status === 'completed';
        const colorVar = live ? '--ws-cyber' : done ? '--ws-ok' : '--ws-tx3';
        return {
          id: `${dep}->${s.step.id}`,
          source: dep,
          target: s.step.id,
          animated: live,
          markerEnd: { type: 'arrowclosed' as const, color: `rgb(var(${colorVar}))` },
          style: {
            stroke: `rgb(var(${colorVar}))`,
            strokeWidth: live ? 2.4 : 1.6,
            opacity: done || live ? 1 : 0.65,
          },
        };
      }),
    );
    return { nodes: flowNodes, edges: flowEdges };
    // byId derived from states; levels from steps — both already in deps via states
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [states, selectedId, onSelect, levels]);

  return (
    <section
      className="overflow-hidden rounded-2xl border border-edge bg-panel/90 shadow-card"
      aria-label="Workflow DAG"
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-edge px-4 py-3">
        <div>
          <h2 className="text-sm font-bold tracking-wide text-tx">Workflow DAG — live execution graph</h2>
          <p className="text-xs text-tx2">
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
              className="inline-flex items-center gap-1.5 rounded-full border border-edge bg-panel2 px-2 py-1 text-tx"
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ background: `rgb(var(${STATUS_STYLE[st].colorVar}))` }}
              />
              {STATUS_STYLE[st].label}
            </span>
          ))}
        </div>
      </header>

      <div data-dag-root className="h-[360px] w-full">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.12 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          panOnDrag
          zoomOnScroll={false}
          preventScrolling={false}
          aria-label="Agent workflow graph"
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="rgb(var(--ws-tx3))" />
        </ReactFlow>
      </div>

      <footer className="flex flex-wrap gap-x-5 gap-y-1 border-t border-edge px-4 py-2.5 text-[11px] text-tx2">
        <span>
          <strong className="text-warn">Amber lock</strong> = human-in-the-loop approval gate
        </span>
        <span>
          Parallel level: <strong className="text-tx">Market · Finance · Technical</strong> run concurrently
        </span>
        <span>Checkpointed after every step — resume replays from failure</span>
      </footer>
    </section>
  );
}
