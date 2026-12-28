/**
 * UI-layer types. Contract types (RunCreate, ApprovalRequest, ApiStepEvent)
 * are GENERATED from docs/openapi.json — see src/api-types.ts (ADR-0006).
 * This module only adds dashboard-internal state shapes on top.
 */
import type { ApiStepEvent } from './api-types';

export type { ApiStepEvent, ApprovalRequest, RunCreate } from './api-types';

export type StepStatus =
  'pending' | 'running' | 'completed' | 'failed' | 'skipped' | 'awaiting_approval' | 'rejected' | 'cancelled';

export interface WorkflowStep {
  id: string;
  agent: string;
  task: string;
  depends_on: string[];
  model: string;
  requires_approval?: boolean;
  /** Demo Mode only: first attempt fails (simulated upstream error), retry succeeds. */
  flaky_first_attempt?: boolean;
  max_retries?: number;
  timeout_s?: number | null;
  approval_expiry_s?: number | null;
  approx_input_tokens: number;
  approx_output_tokens: number;
  latency_ms: number;
}

export interface Workflow {
  id: string;
  name: string;
  description: string;
  steps: WorkflowStep[];
}

export interface StepState {
  step: WorkflowStep;
  status: StepStatus;
  latency_ms?: number;
  tokens?: number;
  input_tokens?: number;
  output_tokens?: number;
  attempts?: number;
  output?: Record<string, unknown>;
  error?: string;
  usd?: number;
}

/** Trace events are the generated API event type plus UI tolerance for extras. */
export interface TraceEvent extends ApiStepEvent {
  /** demo-mode-only fields */
  reason?: string;
  wall_ms?: number;
  status_counts?: Record<string, number>;
}

export const MODEL_PRICES: Record<string, { input: number; output: number }> = {
  'gpt-4o': { input: 2.5, output: 10.0 },
  'gpt-4o-mini': { input: 0.15, output: 0.6 },
  'claude-sonnet': { input: 3.0, output: 15.0 },
  'claude-haiku': { input: 0.25, output: 1.25 },
  'gemini-flash': { input: 0.075, output: 0.3 },
  tool: { input: 0, output: 0 },
};

export function stepCostUsd(step: WorkflowStep): number {
  const p = MODEL_PRICES[step.model] ?? MODEL_PRICES.tool;
  return (
    (step.approx_input_tokens / 1_000_000) * p.input + (step.approx_output_tokens / 1_000_000) * p.output
  );
}

export function fmtInt(n: number): string {
  return n.toLocaleString('en-US');
}

export function fmtUsd(n: number): string {
  if (n === 0) return '$0.00';
  if (n < 0.01) return `$${n.toFixed(4)}`;
  if (n < 1) return `$${n.toFixed(3)}`;
  return `$${n.toFixed(2)}`;
}
