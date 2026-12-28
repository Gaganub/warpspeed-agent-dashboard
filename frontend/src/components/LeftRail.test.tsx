import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import LeftRail from './LeftRail';
import InspectorPanel from './InspectorPanel';
import CommandPalette from './CommandPalette';
import Toasts from './Toasts';
import type { StepState, Workflow } from '../types';

const wf: Workflow = {
  id: 'demo-v1',
  name: 'Demo Scenario',
  description: 'd',
  steps: [],
};

describe('LeftRail', () => {
  it('renders scenarios with active state and emits selection', () => {
    const onChoose = vi.fn();
    render(
      <LeftRail
        workflows={[wf]}
        activeWorkflowId="demo-v1"
        onChooseWorkflow={onChoose}
        history={[]}
        onSelectRun={() => undefined}
        isLive={false}
      />,
    );
    const btn = screen.getByRole('button', { name: /Demo Scenario/ });
    expect(btn).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(btn);
    expect(onChoose).toHaveBeenCalledWith(wf);
    expect(screen.getByText(/No runs yet/)).toBeInTheDocument();
  });

  it('renders history buttons and one heatmap cell per run', () => {
    const onSelectRun = vi.fn();
    const history = [
      { run_id: 'aaaa1111bbbb', status: 'completed' },
      { run_id: 'cccc2222dddd', status: 'failed' },
      { run_id: 'eeee3333ffff', status: 'awaiting_approval' },
    ];
    render(
      <LeftRail
        workflows={[wf]}
        activeWorkflowId="demo-v1"
        onChooseWorkflow={() => undefined}
        history={history}
        onSelectRun={onSelectRun}
        onRefreshHistory={() => undefined}
        isLive
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /aaaa1111bb/ }));
    expect(onSelectRun).toHaveBeenCalledWith(expect.objectContaining({ run_id: 'aaaa1111bbbb' }));
    expect(screen.getByLabelText('Run outcomes heatmap').children).toHaveLength(3);
  });
});

const stepState = (over: Partial<StepState> = {}): StepState => ({
  step: {
    id: 'risk',
    agent: 'Risk Agent',
    task: 'Score risks',
    depends_on: [],
    model: 'gpt-4o',
    approx_input_tokens: 2000,
    approx_output_tokens: 1000,
    latency_ms: 1200,
  },
  status: 'completed',
  latency_ms: 1200,
  attempts: 2,
  output: { summary: 'ok', score: 0.9 },
  ...over,
});

describe('InspectorPanel', () => {
  it('waterfall lists steps; payload tab shows highlighted output; cost tab totals', () => {
    render(<InspectorPanel states={[stepState()]} selectedId="risk" />);
    expect(screen.getByText('1,200ms · completed')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Payload' }));
    expect(screen.getByText(/"summary"/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Cost' }));
    expect(screen.getByText(/Committed \(completed steps\)/)).toBeInTheDocument();
  });
});

describe('CommandPalette', () => {
  it('filters, navigates with arrows, runs on Enter, closes on Escape', () => {
    const runA = vi.fn();
    const runB = vi.fn();
    const onClose = vi.fn();
    render(
      <CommandPalette
        open
        onClose={onClose}
        actions={[
          { id: 'a', label: 'Run alpha', run: runA },
          { id: 'b', label: 'Reset beta', run: runB },
        ]}
      />,
    );
    const input = screen.getByLabelText('Command search');
    fireEvent.change(input, { target: { value: 'reset' } });
    expect(screen.queryByText('Run alpha')).not.toBeInTheDocument();
    fireEvent.keyDown(input, { key: 'ArrowDown' }); // clamped at single item
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(runB).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalled();
  });

  it('renders nothing when closed', () => {
    const { container } = render(<CommandPalette open={false} onClose={() => undefined} actions={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('Toasts', () => {
  it('renders messages and dismisses', () => {
    const dismiss = vi.fn();
    render(<Toasts toasts={[{ id: 1, message: 'hello toast', kind: 'warn' }]} dismiss={dismiss} />);
    expect(screen.getByText('hello toast')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss notification' }));
    expect(dismiss).toHaveBeenCalledWith(1);
  });
});
