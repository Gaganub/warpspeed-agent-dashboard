import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import ApprovalGateModal from './ApprovalGateModal';
import type { StepState, WorkflowStep } from '../types';

const step: WorkflowStep = {
  id: 'risk',
  agent: 'Risk Agent',
  task: 'Synthesize risk register',
  depends_on: ['ingest'],
  model: 'gpt-4o',
  requires_approval: true,
  approx_input_tokens: 2800,
  approx_output_tokens: 1500,
  latency_ms: 1930,
};
const gate: StepState = { step, status: 'awaiting_approval' };

describe('ApprovalGateModal', () => {
  it('renders nothing when there is no gate', () => {
    const { container } = render(
      <ApprovalGateModal gate={null} onApprove={() => undefined} onReject={() => undefined} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('blocks until a decision: approve and reject both wired, payload + estimates shown', () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(<ApprovalGateModal gate={gate} onApprove={onApprove} onReject={onReject} />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('4,300')).toBeInTheDocument(); // est tokens
    expect(screen.getByText(/"policy": "requires_approval = true"/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Reject step/ }));
    expect(onReject).toHaveBeenCalledTimes(1);
    expect(onApprove).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /Approve & continue/ }));
    expect(onApprove).toHaveBeenCalledTimes(1);
  });

  it('Escape rejects (never approves)', () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(<ApprovalGateModal gate={gate} onApprove={onApprove} onReject={onReject} />);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onReject).toHaveBeenCalledTimes(1);
    expect(onApprove).not.toHaveBeenCalled();
  });

  it('expires: countdown shown, buttons disable and onExpire fires', async () => {
    const onExpire = vi.fn();
    render(
      <ApprovalGateModal
        gate={gate}
        expiresAt={Date.now() / 1000 + 0.3}
        onApprove={() => undefined}
        onReject={() => undefined}
        onExpire={onExpire}
      />,
    );
    expect(screen.getByTestId('gate-countdown')).toBeInTheDocument();
    await waitFor(() => expect(onExpire).toHaveBeenCalledTimes(1), { timeout: 3000 });
    expect(screen.getByRole('button', { name: 'Gate expired' })).toBeDisabled();
  });
});
