import type { HistoryRun } from '../hooks/useRunHistory';
import type { Workflow } from '../types';

interface Props {
  workflows: Workflow[];
  activeWorkflowId: string;
  onChooseWorkflow: (wf: Workflow) => void;
  history: HistoryRun[];
  onSelectRun: (run: HistoryRun) => void;
  onRefreshHistory?: () => void;
  isLive: boolean;
}

const HEAT_COLOR: Record<string, string> = {
  completed: 'bg-ok',
  failed: 'bg-bad',
  rejected: 'bg-ember',
  running: 'bg-cyber animate-pulse',
  awaiting_approval: 'bg-warn',
  interrupted: 'bg-royal',
};
const HEAT_FALLBACK = 'bg-edge';

/**
 * Left rail: scenario switcher, run history, and an execution heatmap
 * (activity-graph inspired; newest run at the right edge).
 */
export default function LeftRail({
  workflows,
  activeWorkflowId,
  onChooseWorkflow,
  history,
  onSelectRun,
  onRefreshHistory,
  isLive,
}: Props) {
  const cells = history.slice(-84);
  return (
    <aside aria-label="Run history and scenarios" className="min-w-0 space-y-4">
      <section className="rounded-2xl border border-edge bg-panel/90 p-3 shadow-card">
        <h2 className="px-1 text-[11px] font-bold uppercase tracking-wider text-tx3">Scenarios</h2>
        <div className="mt-2 space-y-1.5" role="group" aria-label="Demo scenarios">
          {workflows.map((wf) => (
            <button
              key={wf.id}
              onClick={() => onChooseWorkflow(wf)}
              aria-pressed={wf.id === activeWorkflowId}
              className={`block w-full rounded-xl px-3 py-2 text-left text-xs font-bold transition ${
                wf.id === activeWorkflowId
                  ? 'bg-cyber text-white dark:text-slate-950'
                  : 'border border-edge bg-panel2 text-tx hover:border-tx3'
              }`}
            >
              {wf.name}
              <span className="block font-mono text-[10px] font-normal">
                {wf.id} · {wf.steps.length} steps
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-edge bg-panel/90 p-3 shadow-card">
        <div className="flex items-center justify-between px-1">
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-tx3">
            {isLive ? 'Run history' : 'Session runs'}
          </h2>
          {isLive && onRefreshHistory && (
            <button onClick={onRefreshHistory} className="text-[11px] font-semibold text-cyber hover:text-tx">
              ↻ refresh
            </button>
          )}
        </div>
        {history.length === 0 ? (
          <p className="px-1 py-3 text-xs leading-relaxed text-tx2" role="status">
            No runs yet.{' '}
            {isLive ? 'Start a live run and it will appear here.' : 'Completed demo runs are recorded here.'}
          </p>
        ) : (
          <ul className="mt-2 space-y-1" aria-label="Recent runs">
            {history.slice(0, 8).map((h) => (
              <li key={h.run_id}>
                <button
                  onClick={() => onSelectRun(h)}
                  className="flex w-full items-center gap-2 rounded-lg border border-edge bg-panel2 px-2.5 py-1.5 text-left font-mono text-[11px] text-tx transition hover:border-tx3"
                  title={h.run_id}
                >
                  <span
                    aria-hidden
                    className={`h-2 w-2 shrink-0 rounded-full ${HEAT_COLOR[h.status] ?? HEAT_FALLBACK}`}
                  />
                  <span className="truncate">{h.run_id.slice(0, 14)}</span>
                  <span className="ml-auto shrink-0 text-tx2">{h.status}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-2xl border border-edge bg-panel/90 p-3 shadow-card">
        <h2 className="px-1 text-[11px] font-bold uppercase tracking-wider text-tx3">Execution heatmap</h2>
        {cells.length === 0 ? (
          <p className="px-1 py-3 text-xs text-tx2" role="status">
            Activity appears after the first run.
          </p>
        ) : (
          <>
            <div className="mt-2 flex flex-wrap gap-1" aria-label="Run outcomes heatmap">
              {cells.map((h, i) => (
                <span
                  key={`${h.run_id}-${i}`}
                  title={`${h.run_id} — ${h.status}`}
                  className={`h-3 w-3 rounded-[4px] ${HEAT_COLOR[h.status] ?? HEAT_FALLBACK}`}
                />
              ))}
            </div>
            <p className="mt-2 px-1 text-[10px] text-tx3">
              newest → · <span className="text-ok">completed</span> · <span className="text-bad">failed</span>{' '}
              · <span className="text-warn">gate</span> · <span className="text-cyber">running</span>
            </p>
          </>
        )}
      </section>
    </aside>
  );
}
