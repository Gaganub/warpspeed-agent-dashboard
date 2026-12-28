import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import AgentMetricsBar from './AgentMetricsBar';
import type { StepState, WorkflowStep } from '../types';

const step = (id: string): WorkflowStep => ({
  id,
  agent: `Agent ${id}`,
  task: `task ${id}`,
  depends_on: [],
  model: 'gpt-4o-mini',
  approx_input_tokens: 1000,
  approx_output_tokens: 500,
  latency_ms: 1000,
});

const states: StepState[] = [
  { step: step('a'), status: 'completed', latency_ms: 1000, tokens: 1500, attempts: 1 },
  { step: step('b'), status: 'completed', latency_ms: 3000, tokens: 1500, attempts: 2 },
  { step: step('c'), status: 'failed', latency_ms: 500 },
  { step: step('d'), status: 'pending' },
];

describe('AgentMetricsBar', () => {
  it('computes success rate, avg latency and tokens from trace data', () => {
    render(<AgentMetricsBar states={states} runStatus="running" />);
    // 2 completed of 3 terminal → 67%
    expect(screen.getByText('67%')).toBeInTheDocument();
    // avg latency of completed steps: (1000+3000)/2
    expect(screen.getByText('2,000 ms')).toBeInTheDocument();
    // tokens: completed only — pending d (1500) and failed c must NOT count (AUDIT G17)
    expect(screen.getByText('3,000')).toBeInTheDocument();
    expect(screen.getByText('2/4 steps completed')).toBeInTheDocument();
  });

  it('shows projected cost before any step completes, accrued after', () => {
    const pending: StepState[] = [{ step: step('a'), status: 'pending' }];
    const { rerender } = render(<AgentMetricsBar states={pending} runStatus="idle" />);
    expect(screen.getByText('projected at list prices')).toBeInTheDocument();
    rerender(<AgentMetricsBar states={states} runStatus="running" />);
    expect(screen.getByText('accrued this run')).toBeInTheDocument();
  });
});
