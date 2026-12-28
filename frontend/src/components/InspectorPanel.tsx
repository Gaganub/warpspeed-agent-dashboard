import { useMemo, useState } from 'react';
import type { StepState } from '../types';
import { fmtInt, fmtUsd, stepCostUsd } from '../types';

interface Props {
  states: StepState[];
  selectedId: string | null;
}

type Tab = 'waterfall' | 'payload' | 'cost';

const BAR_COLOR: Record<string, string> = {
  completed: 'bg-ok',
  running: 'bg-cyber',
  awaiting_approval: 'bg-warn',
  failed: 'bg-bad',
  rejected: 'bg-ember',
  cancelled: 'bg-royal',
};

/** Tiny safe JSON syntax highlighter (token spans, no innerHTML). */
function HighlightedJson({ value }: { value: string }) {
  const tokens = useMemo(() => {
    const parts: Array<{ text: string; cls: string }> = [];
    const re = /("(\\.|[^"\\])*")(\s*:)?|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|(true|false|null)/g;
    let last = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(value)) !== null) {
      if (m.index > last) parts.push({ text: value.slice(last, m.index), cls: 'text-tx2' });
      if (m[1] !== undefined) parts.push({ text: m[1], cls: m[3] ? 'text-cyber' : 'text-mint' });
      else if (m[5] !== undefined) parts.push({ text: m[5], cls: 'text-warn' });
      else parts.push({ text: m[0], cls: 'text-ember' });
      last = m.index + m[0].length;
    }
    if (last < value.length) parts.push({ text: value.slice(last), cls: 'text-tx2' });
    return parts;
  }, [value]);
  return (
    <pre className="overflow-x-auto rounded-lg bg-panel2 p-3 font-mono text-[11px] leading-relaxed">
      {tokens.map((t, i) => (
        <span key={i} className={t.cls}>
          {t.text}
        </span>
      ))}
    </pre>
  );
}

/**
 * Right inspector with three tabs:
 *  - Waterfall: per-step latency bars (critical-path view)
 *  - Payload: selected step output as highlighted, collapsible JSON
 *  - Cost: per-step USD attribution (committed vs projected)
 */
export default function InspectorPanel({ states, selectedId }: Props) {
  const [tab, setTab] = useState<Tab>('waterfall');
  const selected = states.find((s) => s.step.id === selectedId) ?? states[0] ?? null;
  const maxLatency = Math.max(1, ...states.map((s) => s.latency_ms ?? s.step.latency_ms));
  const committedUsd = states
    .filter((s) => s.status === 'completed')
    .reduce((a, s) => a + stepCostUsd(s.step), 0);
  const projectedUsd = states.reduce((a, s) => a + stepCostUsd(s.step), 0);

  const tabBtn = (id: Tab, label: string) => (
    <button
      key={id}
      role="tab"
      aria-selected={tab === id}
      onClick={() => setTab(id)}
      className={`rounded-full px-2.5 py-1 text-[11px] font-bold transition ${
        tab === id
          ? 'bg-cyber text-white dark:text-slate-950'
          : 'border border-edge bg-panel2 text-tx2 hover:border-tx3 hover:text-tx'
      }`}
    >
      {label}
    </button>
  );

  return (
    <aside
      aria-label="Step inspector"
      className="min-w-0 rounded-2xl border border-edge bg-panel/90 p-3 shadow-card lg:sticky lg:top-4"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-[11px] font-bold uppercase tracking-wider text-tx3">Inspector</h2>
        <div role="tablist" aria-label="Inspector views" className="flex gap-1.5">
          {tabBtn('waterfall', 'Waterfall')}
          {tabBtn('payload', 'Payload')}
          {tabBtn('cost', 'Cost')}
        </div>
      </div>

      {tab === 'waterfall' && (
        <div role="tabpanel" aria-label="Latency waterfall" className="mt-3 space-y-2">
          {states.map((s) => {
            const lat = s.latency_ms ?? s.step.latency_ms;
            const pct = Math.max(2, Math.round((lat / maxLatency) * 100));
            return (
              <div key={s.step.id}>
                <div className="flex items-baseline justify-between text-[11px]">
                  <span className="font-mono text-tx">{s.step.id}</span>
                  <span className="text-tx2">
                    {fmtInt(lat)}ms · {s.status}
                  </span>
                </div>
                <div className="mt-0.5 h-2 overflow-hidden rounded-full bg-panel2">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${BAR_COLOR[s.status] ?? 'bg-tx3'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
          <p className="pt-1 text-[10px] text-tx3">
            Bars scaled to the slowest step; pending steps show estimates.
          </p>
        </div>
      )}

      {tab === 'payload' && (
        <div role="tabpanel" aria-label="Selected step payload" className="mt-3">
          {!selected ? (
            <p className="text-xs text-tx2" role="status">
              No step selected.
            </p>
          ) : (
            <>
              <p className="text-xs font-bold text-tx">{selected.step.agent}</p>
              <p className="mt-0.5 text-[11px] leading-relaxed text-tx2">{selected.step.task}</p>
              <p className="mt-1 font-mono text-[10px] text-tx3">
                {selected.step.id} · {selected.step.model} · {selected.status}
                {selected.error ? ` · ${selected.error}` : ''}
              </p>
              <details open className="mt-2">
                <summary className="cursor-pointer text-[11px] font-semibold text-cyber">
                  Output payload (JSON)
                </summary>
                <div className="mt-1.5">
                  <HighlightedJson
                    value={JSON.stringify(
                      selected.output ?? { summary: 'No output yet — step has not completed.' },
                      null,
                      2,
                    )}
                  />
                </div>
              </details>
            </>
          )}
        </div>
      )}

      {tab === 'cost' && (
        <div role="tabpanel" aria-label="Cost breakdown" className="mt-3 space-y-2">
          {states.map((s) => {
            const usd = stepCostUsd(s.step);
            const pct = Math.max(2, Math.round((usd / Math.max(0.0001, projectedUsd)) * 100));
            return (
              <div key={s.step.id} className="flex items-center gap-2 text-[11px]">
                <span className="w-20 shrink-0 truncate font-mono text-tx">{s.step.id}</span>
                <span className="h-2 flex-1 overflow-hidden rounded-full bg-panel2">
                  <span
                    className={`block h-full rounded-full ${s.status === 'completed' ? 'bg-ember' : 'bg-edge'}`}
                    style={{ width: `${pct}%` }}
                  />
                </span>
                <span className="w-14 shrink-0 text-right font-mono text-tx2">{fmtUsd(usd)}</span>
              </div>
            );
          })}
          <div className="border-t border-edge pt-2 text-[11px] leading-relaxed text-tx2">
            Committed (completed steps): <strong className="text-ember">{fmtUsd(committedUsd)}</strong>
            <br />
            Projected (whole workflow): <strong className="text-tx">{fmtUsd(projectedUsd)}</strong>
          </div>
        </div>
      )}
    </aside>
  );
}
