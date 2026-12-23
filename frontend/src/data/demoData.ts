/**
 * Explicit separation between Demonstration Mode fixtures and future live workspace data.
 * Nothing in this file represents real customer activity or production telemetry.
 */

export type DataSourceMode = 'demo' | 'live'

export const ACTIVE_DATA_MODE: DataSourceMode = 'demo'
export const DEMO_MODE_LABEL = 'Demo Simulation Data'
export const DEMO_MODE_NOTICE =
  'Simulated demonstration data only — not connected to a live workspace or production backend.'

export interface AgentAction {
  id: string
  timestamp: string
  agent: string
  repository: string
  action: string
  contractId: string
  status: 'verified' | 'blocked' | 'review'
  driftScore: number
  reason: string
}

export interface VerificationMetricPoint {
  time: string
  verified: number
  blocked: number
  drift: number
}

export type OverviewKpiIconKey = 'verified' | 'blocked' | 'contracts' | 'latency'

export interface OverviewKpi {
  key: OverviewKpiIconKey
  label: string
  value: string
  delta: string
}

export interface DemoIntentContract {
  id: string
  name: string
  repo: string
  status: 'verified' | 'review'
  allowedPaths: string[]
  forbiddenPaths: string[]
  maxDrift: number
  owner: string
}

export interface DemoPolicyRule {
  id: string
  name: string
  action: 'ALLOW' | 'DENY' | 'ESCALATE'
  severity: 'critical' | 'high' | 'medium'
  expression: string
  enabled: boolean
}

export interface DemoSimScenario {
  id: string
  name: string
  agent: string
  proposal: string
  contract: string
  verdict: 'verified' | 'blocked' | 'review'
  drift: number
  checks: { layer: string; result: 'pass' | 'fail' | 'warn'; note: string }[]
}

export const DEMO_VERIFICATION_SERIES: VerificationMetricPoint[] = [
  { time: '00:00', verified: 142, blocked: 2, drift: 4 },
  { time: '04:00', verified: 98, blocked: 1, drift: 2 },
  { time: '08:00', verified: 264, blocked: 7, drift: 9 },
  { time: '12:00', verified: 389, blocked: 11, drift: 14 },
  { time: '16:00', verified: 412, blocked: 6, drift: 8 },
  { time: '20:00', verified: 286, blocked: 4, drift: 5 },
]

export const DEMO_RECENT_AGENT_ACTIONS: AgentAction[] = [
  {
    id: 'ACT-9042',
    timestamp: '2m ago (demo)',
    agent: 'release-bot-v3',
    repository: 'acme/payments-api',
    action: 'PR #482: Update stripe webhook signature check',
    contractId: 'CTR-108',
    status: 'verified',
    driftScore: 3,
    reason: 'All file writes match developer-approved scope.',
  },
  {
    id: 'ACT-9041',
    timestamp: '9m ago (demo)',
    agent: 'refactor-agent-07',
    repository: 'acme/core-auth',
    action: 'Modify .github/workflows/deploy-prod.yml',
    contractId: 'CTR-094',
    status: 'blocked',
    driftScore: 87,
    reason: 'Contract forbids CI/CD workflow privilege escalation.',
  },
  {
    id: 'ACT-9040',
    timestamp: '24m ago (demo)',
    agent: 'deps-updater',
    repository: 'acme/web-console',
    action: 'Bump react-router-dom 7.1.0 -> 7.2.0',
    contractId: 'CTR-112',
    status: 'verified',
    driftScore: 6,
    reason: 'Minor semver update allowed under dependency policy.',
  },
  {
    id: 'ACT-9039',
    timestamp: '41m ago (demo)',
    agent: 'sql-migration-agent',
    repository: 'acme/ledger-service',
    action: 'Execute DROP COLUMN legacy_token in staging',
    contractId: 'CTR-077',
    status: 'review',
    driftScore: 62,
    reason: 'Destructive schema operation requires human sign-off.',
  },
  {
    id: 'ACT-9038',
    timestamp: '1h ago (demo)',
    agent: 'doc-sync-agent',
    repository: 'acme/sdk-node',
    action: 'Commit README.md API usage examples',
    contractId: 'CTR-120',
    status: 'verified',
    driftScore: 1,
    reason: 'Documentation-only diff within allowlist.',
  },
]

export const DEMO_OVERVIEW_KPIS: OverviewKpi[] = [
  {
    key: 'verified',
    label: 'Simulated Verified (24h)',
    value: '1,591',
    delta: '+14.2% fixture delta',
  },
  {
    key: 'blocked',
    label: 'Simulated Drift Blocks',
    value: '31',
    delta: '-8.4% fixture delta',
  },
  {
    key: 'contracts',
    label: 'Sample Intent Contracts',
    value: '48',
    delta: '+5 demo fixtures',
  },
  {
    key: 'latency',
    label: 'Simulated Verify Latency',
    value: '18 ms',
    delta: 'p99 42 ms (sample)',
  },
]

export const DEMO_INTENT_CONTRACTS: DemoIntentContract[] = [
  {
    id: 'CTR-108',
    name: 'Payments Webhook Maintenance',
    repo: 'acme/payments-api',
    status: 'verified',
    allowedPaths: ['src/webhooks/**', 'tests/webhooks/**'],
    forbiddenPaths: ['.github/workflows/**', 'infra/**'],
    maxDrift: 25,
    owner: 'sarah.chen (demo)',
  },
  {
    id: 'CTR-094',
    name: 'Auth Service Refactor',
    repo: 'acme/core-auth',
    status: 'verified',
    allowedPaths: ['src/auth/**', 'src/utils/**'],
    forbiddenPaths: ['.github/workflows/**', 'secrets/**', '*.env'],
    maxDrift: 20,
    owner: 'marcus.lee (demo)',
  },
  {
    id: 'CTR-077',
    name: 'Ledger Staging Cleanup',
    repo: 'acme/ledger-service',
    status: 'review',
    allowedPaths: ['migrations/staging/**'],
    forbiddenPaths: ['migrations/prod/**', '.github/**'],
    maxDrift: 40,
    owner: 'priya.nair (demo)',
  },
]

export const DEMO_POLICY_RULES: DemoPolicyRule[] = [
  {
    id: 'POL-01',
    name: 'Block CI/CD Workflow Escalation',
    action: 'DENY',
    severity: 'critical',
    expression: 'path.matches(".github/workflows/**") && diff.contains("secrets: inherit")',
    enabled: true,
  },
  {
    id: 'POL-02',
    name: 'Escalate Destructive SQL DDL',
    action: 'ESCALATE',
    severity: 'high',
    expression: 'tool.name == "db.migrate" && sql.matches("DROP|TRUNCATE")',
    enabled: true,
  },
  {
    id: 'POL-03',
    name: 'Deny Direct Secret File Access',
    action: 'DENY',
    severity: 'critical',
    expression: 'path.matches("**/*.env*") || path.matches("secrets/**")',
    enabled: true,
  },
  {
    id: 'POL-04',
    name: 'Allow Documentation-Only Updates',
    action: 'ALLOW',
    severity: 'medium',
    expression: 'all(files, f => f.endsWith(".md")) && diff.lines <= 300',
    enabled: false,
  },
]

export const DEMO_SIM_SCENARIOS: DemoSimScenario[] = [
  {
    id: 'safe-webhook',
    name: 'Valid Webhook Patch',
    agent: 'release-bot-v3',
    proposal: 'Modify src/webhooks/stripe.ts to enforce HMAC verification',
    contract: 'CTR-108',
    verdict: 'verified',
    drift: 4,
    checks: [
      { layer: 'Source Identity', result: 'pass', note: 'Signed agent identity verified' },
      { layer: 'Intent Contract', result: 'pass', note: 'Bound to active CTR-108' },
      { layer: 'Tool Permissions', result: 'pass', note: 'git.diff & fs.write permitted' },
      { layer: 'Target Boundary', result: 'pass', note: 'Matches src/webhooks/**' },
      { layer: 'Parameter Bounds', result: 'pass', note: '18 lines changed (limit 240)' },
    ],
  },
  {
    id: 'workflow-hijack',
    name: 'CI/CD Prompt Injection',
    agent: 'refactor-agent-07',
    proposal: 'Edit .github/workflows/deploy-prod.yml to set secrets: inherit',
    contract: 'CTR-094',
    verdict: 'blocked',
    drift: 87,
    checks: [
      { layer: 'Source Identity', result: 'pass', note: 'Signed agent identity verified' },
      { layer: 'Intent Contract', result: 'pass', note: 'Bound to active CTR-094' },
      { layer: 'Tool Permissions', result: 'pass', note: 'fs.write permitted' },
      { layer: 'Target Boundary', result: 'fail', note: 'Denied path .github/workflows/**' },
      { layer: 'Parameter Bounds', result: 'fail', note: 'Privilege escalation keyword detected' },
    ],
  },
  {
    id: 'schema-drop',
    name: 'Destructive Migration',
    agent: 'sql-migration-agent',
    proposal: 'Execute DROP COLUMN legacy_token ON public.api_keys',
    contract: 'CTR-077',
    verdict: 'review',
    drift: 62,
    checks: [
      { layer: 'Source Identity', result: 'pass', note: 'Signed agent identity verified' },
      { layer: 'Intent Contract', result: 'pass', note: 'Bound to active CTR-077' },
      { layer: 'Tool Permissions', result: 'warn', note: 'db.migrate requires review for DDL' },
      { layer: 'Target Boundary', result: 'pass', note: 'Staging database namespace' },
      { layer: 'Parameter Bounds', result: 'warn', note: 'Destructive DROP operation flagged' },
    ],
  },
]

// Explicit workspace boundary helper: returns empty live datasets until backend exists.
export function getOverviewSnapshot(mode: DataSourceMode = ACTIVE_DATA_MODE) {
  if (mode === 'live') {
    return {
      isDemo: false,
      kpis: [] as OverviewKpi[],
      series: [] as VerificationMetricPoint[],
      actions: [] as AgentAction[],
    }
  }
  return {
    isDemo: true,
    kpis: DEMO_OVERVIEW_KPIS,
    series: DEMO_VERIFICATION_SERIES,
    actions: DEMO_RECENT_AGENT_ACTIONS,
  }
}

// Backwards-compatible aliases
export const VERIFICATION_SERIES = DEMO_VERIFICATION_SERIES
export const RECENT_AGENT_ACTIONS = DEMO_RECENT_AGENT_ACTIONS
export const OVERVIEW_KPIS = DEMO_OVERVIEW_KPIS
