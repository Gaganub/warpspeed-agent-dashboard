import type { Workflow, WorkflowStep } from '../types';

/**
 * Rich, realistic Demo Mode data — works out-of-the-box with zero API keys.
 * Models an enterprise deep-tech diligence run (Series B) so anyone can
 * explore multi-step agent traces in seconds.
 */
export const DEMO_WORKFLOW: Workflow = {
  id: 'diligence-v1',
  name: 'Deep-Tech Diligence — Series B',
  description:
    'Multi-agent diligence: research, financial + technical audit in parallel, risk synthesis behind a human approval gate, IC memo drafting.',
  steps: [
    {
      id: 'ingest',
      agent: 'Research Agent',
      model: 'gpt-4o-mini',
      task: 'Ingest data room: pitch deck, financials, cap table, contracts.',
      depends_on: [],
      approx_input_tokens: 8400,
      approx_output_tokens: 1240,
      latency_ms: 1420,
      max_retries: 2,
    },
    {
      id: 'market',
      agent: 'Market Agent',
      model: 'gpt-4o',
      task: 'Size TAM/SAM/SOM and map competitive landscape (14 rivals tracked).',
      depends_on: ['ingest'],
      approx_input_tokens: 3210,
      approx_output_tokens: 2084,
      latency_ms: 2180,
      max_retries: 2,
    },
    {
      id: 'financials',
      agent: 'Finance Agent',
      model: 'gpt-4o',
      task: 'Audit ARR $18.4M, burn multiple 1.7×, runway 21 mo, NRR 118%.',
      depends_on: ['ingest'],
      approx_input_tokens: 4180,
      approx_output_tokens: 1822,
      latency_ms: 2640,
      max_retries: 2,
    },
    {
      id: 'technical',
      agent: 'Tech Audit Agent',
      model: 'claude-sonnet',
      task: 'Review architecture, $41k/mo infra cost, SOC 2 posture, tech debt.',
      depends_on: ['ingest'],
      approx_input_tokens: 5430,
      approx_output_tokens: 2318,
      latency_ms: 3120,
      max_retries: 2,
      flaky_first_attempt: true,
    },
    {
      id: 'risk',
      agent: 'Risk Agent',
      model: 'gpt-4o',
      requires_approval: true,
      task: 'Synthesize risk register across market, finance and tech tracks.',
      depends_on: ['market', 'financials', 'technical'],
      approx_input_tokens: 2860,
      approx_output_tokens: 1512,
      latency_ms: 1930,
      max_retries: 1,
    },
    {
      id: 'memo',
      agent: 'Drafting Agent',
      model: 'gpt-4o',
      task: 'Draft IC memo: recommendation, valuation bridge, term-sheet risks.',
      depends_on: ['risk'],
      approx_input_tokens: 3640,
      approx_output_tokens: 2910,
      latency_ms: 2410,
      max_retries: 2,
    },
  ],
};

export const SUPPORT_WORKFLOW: Workflow = {
  id: 'support-triage-v1',
  name: 'Support Ticket Triage',
  description:
    'Classify, enrich and draft replies for inbound support tickets — with a human gate before sending.',
  steps: [
    {
      id: 'classify',
      agent: 'Classifier',
      model: 'gpt-4o-mini',
      task: 'Classify ticket intent, sentiment and priority.',
      depends_on: [],
      approx_input_tokens: 920,
      approx_output_tokens: 310,
      latency_ms: 720,
      max_retries: 2,
    },
    {
      id: 'enrich',
      agent: 'Enrichment Agent',
      model: 'gpt-4o-mini',
      task: 'Attach account history, usage telemetry and prior tickets.',
      depends_on: ['classify'],
      approx_input_tokens: 1410,
      approx_output_tokens: 520,
      latency_ms: 1040,
      max_retries: 2,
    },
    {
      id: 'draft',
      agent: 'Reply Agent',
      model: 'gpt-4o',
      requires_approval: true,
      task: 'Draft resolution reply — human approval required before send.',
      depends_on: ['enrich'],
      approx_input_tokens: 1120,
      approx_output_tokens: 840,
      latency_ms: 1310,
      max_retries: 1,
    },
  ],
};

export const INCIDENT_WORKFLOW: Workflow = {
  id: 'incident-response-v1',
  name: 'Incident Response — Sev-2',
  description:
    'Synthetic Sev-2 drill: triage the alert, fan out across logs/metrics/deploys in parallel, gate the mitigation, then verify and draft the postmortem draft. The logs step is flaky (simulated 503).',
  steps: [
    {
      id: 'detect',
      agent: 'Triage Agent',
      model: 'gpt-4o-mini',
      task: 'Parse alert: checkout error-rate burn at 6.2%/h, region eu-west.',
      depends_on: [],
      approx_input_tokens: 1800,
      approx_output_tokens: 640,
      latency_ms: 980,
      max_retries: 2,
    },
    {
      id: 'logs',
      agent: 'Logs Agent',
      model: 'gpt-4o-mini',
      task: 'Correlate error signatures across 42 services, last 30 min.',
      depends_on: ['detect'],
      approx_input_tokens: 9200,
      approx_output_tokens: 1730,
      latency_ms: 2380,
      max_retries: 2,
      flaky_first_attempt: true,
    },
    {
      id: 'metrics',
      agent: 'Metrics Agent',
      model: 'gpt-4o',
      task: 'Check saturation: p95 latency, CPU, queue depth vs SLOs.',
      depends_on: ['detect'],
      approx_input_tokens: 3100,
      approx_output_tokens: 1120,
      latency_ms: 1740,
      max_retries: 2,
    },
    {
      id: 'deploys',
      agent: 'Deploy Agent',
      model: 'gpt-4o',
      task: 'Diff deploys in the last 2 h against the error onset window.',
      depends_on: ['detect'],
      approx_input_tokens: 2740,
      approx_output_tokens: 980,
      latency_ms: 2010,
      max_retries: 2,
    },
    {
      id: 'mitigate',
      agent: 'Mitigation Agent',
      model: 'gpt-4o',
      requires_approval: true,
      approval_expiry_s: 300,
      task: 'Roll back payments-api to previous build and drain queue — human approval required.',
      depends_on: ['logs', 'metrics', 'deploys'],
      approx_input_tokens: 2210,
      approx_output_tokens: 860,
      latency_ms: 1640,
      max_retries: 1,
    },
    {
      id: 'verify',
      agent: 'Verify Agent',
      model: 'gpt-4o-mini',
      task: 'Watch error rate for 5 min post-mitigation; confirm return to baseline.',
      depends_on: ['mitigate'],
      approx_input_tokens: 1460,
      approx_output_tokens: 520,
      latency_ms: 1210,
      max_retries: 2,
    },
    {
      id: 'postmortem',
      agent: 'Scribe Agent',
      model: 'gpt-4o',
      task: 'Draft blameless postmortem with timeline and follow-up actions.',
      depends_on: ['verify'],
      approx_input_tokens: 2980,
      approx_output_tokens: 1640,
      latency_ms: 1870,
      max_retries: 2,
    },
  ],
};

export const VENDOR_WORKFLOW: Workflow = {
  id: 'vendor-risk-review-v1',
  name: 'Vendor Risk Review',
  description:
    'Synthetic vendor onboarding: security, financial and compliance reviews in parallel, then a legal gate (60s demo expiry — let it lapse to see auto-reject) before onboarding.',
  steps: [
    {
      id: 'intake',
      agent: 'Intake Agent',
      model: 'gpt-4o-mini',
      task: 'Parse vendor dossier: services, data classes, subprocessors.',
      depends_on: [],
      approx_input_tokens: 2400,
      approx_output_tokens: 780,
      latency_ms: 860,
      max_retries: 2,
    },
    {
      id: 'security',
      agent: 'Security Reviewer',
      model: 'gpt-4o',
      task: 'Review SOC 2 report, pen-test summary, encryption posture.',
      depends_on: ['intake'],
      approx_input_tokens: 4610,
      approx_output_tokens: 1290,
      latency_ms: 1960,
      max_retries: 2,
    },
    {
      id: 'financial',
      agent: 'Financial Reviewer',
      model: 'gpt-4o',
      task: 'Assess runway, insurance coverage and concentration risk.',
      depends_on: ['intake'],
      approx_input_tokens: 2870,
      approx_output_tokens: 1010,
      latency_ms: 1720,
      max_retries: 2,
    },
    {
      id: 'compliance',
      agent: 'Compliance Reviewer',
      model: 'claude-sonnet',
      task: 'Map data-processing terms to GDPR/CCPA obligations.',
      depends_on: ['intake'],
      approx_input_tokens: 3340,
      approx_output_tokens: 1180,
      latency_ms: 2090,
      max_retries: 2,
    },
    {
      id: 'legal',
      agent: 'Legal Agent',
      model: 'gpt-4o',
      requires_approval: true,
      approval_expiry_s: 60,
      task: 'Approve DPA signature and vendor onboarding — auto-rejects after 60s.',
      depends_on: ['security', 'financial', 'compliance'],
      approx_input_tokens: 1990,
      approx_output_tokens: 720,
      latency_ms: 1430,
      max_retries: 1,
    },
    {
      id: 'onboard',
      agent: 'Onboarding Agent',
      model: 'gpt-4o-mini',
      task: 'Provision accounts, SSO and data-processing records.',
      depends_on: ['legal'],
      approx_input_tokens: 1320,
      approx_output_tokens: 610,
      latency_ms: 1090,
      max_retries: 2,
    },
  ],
};

export const DEMO_WORKFLOWS: Workflow[] = [
  DEMO_WORKFLOW,
  SUPPORT_WORKFLOW,
  INCIDENT_WORKFLOW,
  VENDOR_WORKFLOW,
];

/** Realistic structured outputs surfaced in the trace inspector. */
export const DEMO_OUTPUTS: Record<string, Record<string, unknown>> = {
  ingest: {
    summary: 'Data room indexed: 214 files, 38.2 MB. Cap table reconciled to Carta export.',
    artifacts: ['ingest/deck_summary.md', 'ingest/cap_table.csv'],
    entities_extracted: 127,
    confidence: 0.98,
  },
  market: {
    summary: 'TAM $42B → SAM $6.8B → SOM $410M (3-yr). 3 whitespace segments vs 14 tracked rivals.',
    tam_usd: '42B',
    sam_usd: '6.8B',
    som_usd: '410M',
    competitors_tracked: 14,
    confidence: 0.91,
  },
  financials: {
    summary: 'ARR $18.4M +212% YoY · Burn multiple 1.7× · Runway 21 mo · NRR 118% · Gross margin 74%.',
    arr_usd: '18.4M',
    burn_multiple: 1.7,
    runway_months: 21,
    nrr_pct: 118,
    confidence: 0.96,
  },
  technical: {
    summary:
      'Event-driven AWS/K8s stack. Infra $41k/mo (9% of ARR). SOC 2 Type II in flight; 2 debt hotspots.',
    infra_usd_month: 41000,
    soc2: 'Type II — observation window',
    hotspots: ['billing-service coupling', 'legacy etl pipeline'],
    confidence: 0.93,
  },
  risk: {
    summary:
      '7 risks scored: 2 high (concentration, hiring), 4 medium, 1 low. Blast radius quantified per risk.',
    high_risks: ['customer concentration — top 3 = 47% ARR', 'key-person hiring in ML infra'],
    confidence: 0.89,
  },
  memo: {
    summary:
      'IC memo drafted (9 pp.): RECOMMEND proceed — $22M Series B at $140M pre, subject to concentration covenants.',
    recommendation: 'PROCEED',
    raise_usd: '22M',
    pre_money_usd: '140M',
    pages: 9,
    confidence: 0.94,
  },
  classify: { summary: 'Intent: billing-dispute · Priority P2 · Sentiment -0.4', confidence: 0.97 },
  enrich: { summary: 'Account: Enterprise tier, 340 seats, 3 open tickets, last NPS 8.', confidence: 0.95 },
  draft: {
    summary: 'Resolution reply drafted with credit offer; awaiting human approval to send.',
    confidence: 0.92,
  },
  detect: {
    summary: 'Alert parsed: checkout error budget burning 6.2%/h in eu-west (synthetic drill).',
    confidence: 0.97,
  },
  logs: {
    summary: 'Signature spike traced to payments-api NullPointer in retry path after deploy #4821.',
    top_signature: 'NullValueError ×18.4k/min',
    confidence: 0.89,
  },
  metrics: {
    summary: 'p95 210ms → 1.9s on checkout; CPU 41%, queue depth nominal — not saturation.',
    p95_ms: 1900,
    confidence: 0.94,
  },
  deploys: {
    summary: 'Deploy #4821 (payments-api) landed 12 min before onset; no other changes in window.',
    suspicious_deploy: '#4821',
    confidence: 0.92,
  },
  mitigate: {
    summary: 'Rollback plan staged: payments-api → build 4820, drain 3.1k queued jobs, page owner.',
    confidence: 0.88,
  },
  verify: { summary: 'Error rate back under 0.1% for 5 min — baseline restored.', confidence: 0.95 },
  postmortem: {
    summary: 'Postmortem drafted: timeline, contributing factors, 4 follow-ups (canary analysis first).',
    follow_ups: 4,
    confidence: 0.9,
  },
  intake: {
    summary: 'Vendor dossier parsed: 3 data classes, 5 subprocessors, DPA attached.',
    confidence: 0.96,
  },
  security: {
    summary: 'SOC 2 Type II clean; pen-test 1 medium (expired cert rotation) — remediation dated.',
    findings: 1,
    confidence: 0.91,
  },
  financial: {
    summary: 'Runway 26 mo, $25M cash, cyber insurance $5M — acceptable concentration.',
    runway_months: 26,
    confidence: 0.9,
  },
  compliance: {
    summary: 'DPA maps to GDPR Art. 28; SCCs present; sub-processor notice period 30d ≥ policy.',
    confidence: 0.93,
  },
  legal: { summary: 'DPA signature + onboarding approved for signature ceremony.', confidence: 0.87 },
  onboard: { summary: 'Accounts provisioned, SSO enforced, processing register updated.', confidence: 0.98 },
};

export function stepsByLevel(steps: WorkflowStep[]): WorkflowStep[][] {
  const byId = new Map(steps.map((s) => [s.id, s]));
  const depth = new Map<string, number>();
  const depthOf = (id: string): number => {
    if (depth.has(id)) return depth.get(id)!;
    const s = byId.get(id);
    const d = !s || s.depends_on.length === 0 ? 0 : 1 + Math.max(...s.depends_on.map(depthOf));
    depth.set(id, d);
    return d;
  };
  steps.forEach((s) => depthOf(s.id));
  const levels: WorkflowStep[][] = [];
  for (const s of steps) {
    const d = depth.get(s.id)!;
    (levels[d] ??= []).push(s);
  }
  return levels;
}
