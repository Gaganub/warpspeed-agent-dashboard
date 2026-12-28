import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import ExecutionTraceLog from './ExecutionTraceLog';
import type { StepState, TraceEvent, WorkflowStep } from '../types';

const step: WorkflowStep = {
  id: 'a',
  agent: 'Agent A',
  task: 'do thing',
  depends_on: [],
  model: 'gpt-4o',
  approx_input_tokens: 1000,
  approx_output_tokens: 500,
  latency_ms: 1200,
};
const states: StepState[] = [{ step, status: 'completed', latency_ms: 1200, tokens: 1500, attempts: 1 }];

describe('ExecutionTraceLog', () => {
  it('renders the step row with latency/tokens/cost/status', () => {
    render(<ExecutionTraceLog states={states} events={[]} selectedId="a" onSelect={() => undefined} />);
    expect(screen.getAllByText('Agent A').length).toBeGreaterThanOrEqual(1); // table row + inspector heading
    expect(screen.getAllByText('1,200 ms').length).toBeGreaterThanOrEqual(1); // table cell + inspector
    expect(screen.getAllByText('1,500').length).toBeGreaterThanOrEqual(1); // table cell + inspector
    expect(screen.getAllByText('completed').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Awaiting run/)).toBeInTheDocument();
  });

  it('streams incrementally: new events appear on rerender without duplicating old ones', () => {
    const e1: TraceEvent = {
      type: 'step_started',
      step_id: 'a',
      agent: 'Agent A',
      attempts: 1,
      ts: 1700000000000,
    };
    const { rerender } = render(
      <ExecutionTraceLog states={states} events={[e1]} selectedId="a" onSelect={() => undefined} />,
    );
    expect(screen.getByText(/a started/)).toBeInTheDocument();
    const e2: TraceEvent = {
      type: 'approval_applied',
      step_id: 'a',
      decision: 'approve',
      actor: 'partner@x.io',
      ts: 1700000001000,
    };
    rerender(
      <ExecutionTraceLog states={states} events={[e1, e2]} selectedId="a" onSelect={() => undefined} />,
    );
    expect(screen.getByText(/a started/)).toBeInTheDocument();
    expect(screen.getByText(/gate approve on a by partner@x\.io \(audited\)/)).toBeInTheDocument();
  });
});
