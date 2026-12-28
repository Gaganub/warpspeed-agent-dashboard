import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import WorkflowDAGView from './WorkflowDAGView';
import type { StepState, WorkflowStep } from '../types';

const mk = (id: string, deps: string[] = []): WorkflowStep => ({
  id,
  agent: `Agent-${id}`,
  task: `t${id}`,
  depends_on: deps,
  model: 'gpt-4o',
  approx_input_tokens: 100,
  approx_output_tokens: 50,
  latency_ms: 800,
});

describe('WorkflowDAGView', () => {
  it('renders node states and legend', () => {
    const states: StepState[] = [
      { step: mk('ingest'), status: 'completed' },
      { step: mk('risk', ['ingest']), status: 'awaiting_approval' },
    ];
    states[1].step = { ...states[1].step, requires_approval: true };
    render(<WorkflowDAGView states={states} selectedId="ingest" onSelect={() => undefined} />);
    expect(screen.getByText('Agent-ingest')).toBeInTheDocument();
    expect(screen.getByText('Agent-risk')).toBeInTheDocument();
    expect(screen.getAllByText('COMPLETED').length).toBeGreaterThan(0);
    expect(screen.getAllByText('APPROVAL GATE').length).toBeGreaterThan(0);
  });

  it('selects a node on click and on Enter key', () => {
    const onSelect = vi.fn();
    const states: StepState[] = [{ step: mk('ingest'), status: 'pending' }];
    render(<WorkflowDAGView states={states} selectedId={null} onSelect={onSelect} />);
    const node = screen.getByRole('button', { name: /Agent-ingest/ });
    fireEvent.click(node);
    expect(onSelect).toHaveBeenCalledWith('ingest');
    fireEvent.keyDown(node, { key: 'Enter' });
    expect(onSelect).toHaveBeenCalledTimes(2);
  });
});
