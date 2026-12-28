"""Built-in workflow definitions (data only, ADR-0007).

These fixtures drive both the API demo workflows and (mirrored in shape)
the frontend Demo Mode traces.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Demo workflows (also drive frontend Demo Mode)
# ---------------------------------------------------------------------------
DEMO_WORKFLOW: dict[str, Any] = {
    "id": "diligence-v1",
    "name": "Deep-Tech Diligence — Series B",
    "description": "Multi-agent diligence: research, financial + technical audit in parallel, "
                   "risk synthesis behind a human approval gate, IC memo drafting.",
    "steps": [
        {"id": "ingest", "agent": "Research Agent", "task": "Ingest data room: pitch deck, financials, cap table.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 8400, "approx_output_tokens": 1200, "latency_ms": 1400},
        {"id": "market", "agent": "Market Agent", "task": "Size TAM/SAM/SOM and map competitive landscape.",
         "depends_on": ["ingest"], "model": "gpt-4o", "approx_input_tokens": 3200, "approx_output_tokens": 2100, "latency_ms": 2200},
        {"id": "financials", "agent": "Finance Agent", "task": "Audit ARR, burn multiple, runway and unit economics.",
         "depends_on": ["ingest"], "model": "gpt-4o", "approx_input_tokens": 4100, "approx_output_tokens": 1800, "latency_ms": 2600},
        {"id": "technical", "agent": "Tech Audit Agent", "task": "Review architecture, infra costs and security posture.",
         "depends_on": ["ingest"], "model": "claude-sonnet", "approx_input_tokens": 5400, "approx_output_tokens": 2300, "latency_ms": 3100},
        {"id": "risk", "agent": "Risk Agent", "task": "Synthesize risk register across market, finance and tech tracks.",
         "depends_on": ["market", "financials", "technical"], "model": "gpt-4o", "requires_approval": True,
         "approval_expiry_s": 300,
         "approx_input_tokens": 2800, "approx_output_tokens": 1500, "latency_ms": 1900},
        {"id": "memo", "agent": "Drafting Agent", "task": "Draft IC memo with recommendation and term-sheet risks.",
         "depends_on": ["risk"], "model": "gpt-4o", "approx_input_tokens": 3600, "approx_output_tokens": 2900, "latency_ms": 2400},
    ],
}
SUPPORT_WORKFLOW: dict[str, Any] = {
    "id": "support-triage-v1",
    "name": "Support Ticket Triage",
    "description": "Classify, enrich and draft replies for inbound support tickets.",
    "steps": [
        {"id": "classify", "agent": "Classifier", "task": "Classify ticket intent and priority.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 900, "approx_output_tokens": 300, "latency_ms": 700},
        {"id": "enrich", "agent": "Enrichment Agent", "task": "Attach account history and telemetry.",
         "depends_on": ["classify"], "model": "gpt-4o-mini", "approx_input_tokens": 1400, "approx_output_tokens": 500, "latency_ms": 1000},
        {"id": "draft", "agent": "Reply Agent", "task": "Draft resolution reply for human send.",
         "depends_on": ["enrich"], "model": "gpt-4o", "requires_approval": True, "approval_expiry_s": 300,
         "approx_input_tokens": 1100, "approx_output_tokens": 800, "latency_ms": 1300},
    ],
}
WORKFLOWS: list[dict[str, Any]] = [DEMO_WORKFLOW, SUPPORT_WORKFLOW]
