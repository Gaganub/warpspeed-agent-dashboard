export type StepStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | 'skipped'
  | 'awaiting_approval'
  | 'rejected';

export interface WorkflowStep {
  id: string;
  agent: string;
  task: string;
  depends_on: string[];
  model: string;
  requires_approval?: boolean;
  max_retries?: number;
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

export interface TraceEvent {
  type: string;
  step_id?: string;
  agent?: string;
  task?: string;
  model?: string;
  latency_ms?: number;
  tokens?: number;
  est_tokens?: number;
  attempts?: number;
  error?: string;
  output?: Record<string, unknown>;
  payload?: Record<string, unknown>;
  ts?: number;
  message?: string;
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
  return (step.approx_input_tokens / 1_000_000) * p.input + (step.approx_output_tokens / 1_000_000) * p.output;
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
