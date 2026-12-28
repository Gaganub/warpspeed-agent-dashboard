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

INCIDENT_WORKFLOW: dict[str, Any] = {
    "id": "incident-response-v1",
    "name": "Incident Response — Sev-2",
    "description": "Synthetic Sev-2 drill: triage, parallel logs/metrics/deploys fan-out, "
                   "gated mitigation, verify, postmortem draft.",
    "steps": [
        {"id": "detect", "agent": "Triage Agent", "task": "Parse alert: checkout error-rate burn in eu-west.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 1800, "approx_output_tokens": 640, "latency_ms": 980},
        {"id": "logs", "agent": "Logs Agent", "task": "Correlate error signatures across services, last 30 min.",
         "depends_on": ["detect"], "model": "gpt-4o-mini", "approx_input_tokens": 9200, "approx_output_tokens": 1730, "latency_ms": 2380},
        {"id": "metrics", "agent": "Metrics Agent", "task": "Check saturation: p95 latency, CPU, queue depth vs SLOs.",
         "depends_on": ["detect"], "model": "gpt-4o", "approx_input_tokens": 3100, "approx_output_tokens": 1120, "latency_ms": 1740},
        {"id": "deploys", "agent": "Deploy Agent", "task": "Diff deploys in the last 2 h against error onset.",
         "depends_on": ["detect"], "model": "gpt-4o", "approx_input_tokens": 2740, "approx_output_tokens": 980, "latency_ms": 2010},
        {"id": "mitigate", "agent": "Mitigation Agent", "task": "Roll back payments-api and drain queue (gated).",
         "depends_on": ["logs", "metrics", "deploys"], "model": "gpt-4o", "requires_approval": True, "approval_expiry_s": 300,
         "approx_input_tokens": 2210, "approx_output_tokens": 860, "latency_ms": 1640},
        {"id": "verify", "agent": "Verify Agent", "task": "Confirm error rate returns to baseline post-mitigation.",
         "depends_on": ["mitigate"], "model": "gpt-4o-mini", "approx_input_tokens": 1460, "approx_output_tokens": 520, "latency_ms": 1210},
        {"id": "postmortem", "agent": "Scribe Agent", "task": "Draft blameless postmortem with follow-ups.",
         "depends_on": ["verify"], "model": "gpt-4o", "approx_input_tokens": 2980, "approx_output_tokens": 1640, "latency_ms": 1870},
    ],
}
VENDOR_WORKFLOW: dict[str, Any] = {
    "id": "vendor-risk-review-v1",
    "name": "Vendor Risk Review",
    "description": "Synthetic vendor onboarding: parallel security/financial/compliance reviews, "
                   "legal gate with 60s expiry, then onboarding.",
    "steps": [
        {"id": "intake", "agent": "Intake Agent", "task": "Parse vendor dossier: data classes, subprocessors.",
         "depends_on": [], "model": "gpt-4o-mini", "approx_input_tokens": 2400, "approx_output_tokens": 780, "latency_ms": 860},
        {"id": "security", "agent": "Security Reviewer", "task": "Review SOC 2, pen-test summary, encryption posture.",
         "depends_on": ["intake"], "model": "gpt-4o", "approx_input_tokens": 4610, "approx_output_tokens": 1290, "latency_ms": 1960},
        {"id": "financial", "agent": "Financial Reviewer", "task": "Assess runway, insurance and concentration risk.",
         "depends_on": ["intake"], "model": "gpt-4o", "approx_input_tokens": 2870, "approx_output_tokens": 1010, "latency_ms": 1720},
        {"id": "compliance", "agent": "Compliance Reviewer", "task": "Map DPA terms to GDPR/CCPA obligations.",
         "depends_on": ["intake"], "model": "claude-sonnet", "approx_input_tokens": 3340, "approx_output_tokens": 1180, "latency_ms": 2090},
        {"id": "legal", "agent": "Legal Agent", "task": "Approve DPA signature and onboarding (gated, 60s expiry).",
         "depends_on": ["security", "financial", "compliance"], "model": "gpt-4o", "requires_approval": True, "approval_expiry_s": 60,
         "approx_input_tokens": 1990, "approx_output_tokens": 720, "latency_ms": 1430},
        {"id": "onboard", "agent": "Onboarding Agent", "task": "Provision accounts, SSO and processing records.",
         "depends_on": ["legal"], "model": "gpt-4o-mini", "approx_input_tokens": 1320, "approx_output_tokens": 610, "latency_ms": 1090},
    ],
}

WORKFLOWS: list[dict[str, Any]] = [
    DEMO_WORKFLOW, SUPPORT_WORKFLOW, INCIDENT_WORKFLOW, VENDOR_WORKFLOW,
]
