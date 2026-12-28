"""Request/response schemas for the /v1 API (ADR-0006/0009)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RunCreate(BaseModel):
    workflow_id: str | None = None
    steps: list[dict[str, Any]] | None = None
    auto_approve: bool = False  # explicit policy: gates auto-approved by token
    idempotency_key: str | None = Field(
        default=None, description="Alternative to the Idempotency-Key header (ADR-0009)")


class Approval(BaseModel):
    token: str = Field(description="Single-use gate token from the approval_required SSE event")
    step_id: str | None = Field(default=None, description="Gate step; inferred from token if omitted")
    decision: str = Field(default="approve", pattern="^(approve|reject)$")
    actor: str = "operator"
