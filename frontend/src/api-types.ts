/**
 * GENERATED from docs/openapi.json by scripts/gen_frontend_types.py — do not edit.
 * CI regenerates and fails on diff (ADR-0006). OpenAPI version: 3.1.0, API 2.1.0.
 */

export interface RunCreate {
  auto_approve?: boolean;
  idempotency_key?: string;
  steps?: Record<string, unknown>[];
  workflow_id?: string;
}

export interface ApprovalRequest {
  actor?: string;
  decision?: string;
  step_id?: string;
  token: string;
}

/** SSE event payload (persisted event log, ADR-0003). seq is the per-run
 * monotonic id used for Last-Event-ID resume. */
export interface ApiStepEvent {
  seq?: number;
  type: string;
  run_id?: string;
  step_id?: string;
  agent?: string;
  task?: string;
  model?: string;
  latency_ms?: number;
  tokens?: number;
  attempts?: number;
  attempt?: number;
  outcome?: string;
  error?: string;
  decision?: string;
  actor?: string;
  approval_token?: string;
  expires_at?: number | null;
  est_tokens?: number;
  output?: Record<string, unknown>;
  payload?: Record<string, unknown>;
  message?: string;
  status?: string;
  ts?: number;
  [key: string]: unknown;
}
