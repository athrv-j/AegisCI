import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Shield, Plus, Play, Loader2, RefreshCw, CheckCircle2, History } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface PolicyRule {
  id: string
  code: string
  name: string
  action: 'allow' | 'deny' | 'escalate'
  severity: 'critical' | 'high' | 'medium' | 'low'
  expression: string
  conditions: {
    actions?: string[]
    resources?: string[]
    min_risk_score?: number | null
  }
  version: number
  priority: number
  is_enabled: boolean
}

interface ProposalRef {
  id: string
  tool_name: string
  target_path: string | null
  summary: string
}

interface MatchedRule {
  id: string
  code: string
  name: string
  version: number
  priority: number
  action: string
  detail: string
}

interface RiskFactor {
  factor: string
  points: number
  detail: string
}

interface PolicyDecision {
  id: string
  proposal_id: string
  policy_version_snapshot: string | null
  contract_compatibility: string | null
  intent_outcome: string | null
  verdict: 'allow' | 'deny' | 'escalate'
  risk_score: number
  latency_ms: number | null
  reason: string
  matched_rules: MatchedRule[]
  risk_factors: RiskFactor[]
  decision_hash: string | null
  executed: boolean
  decided_at: string
}

interface AuditEntry {
  id: string
  event_type: string
  rule_code: string
  rule_version: number
  created_at: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

function verdictVariant(v: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (v === 'allow') return 'verified'
  if (v === 'deny') return 'blocked'
  if (v === 'escalate') return 'review'
  return 'neutral'
}

export function PolicyEnginePage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [rules, setRules] = useState<PolicyRule[]>([])
  const [proposals, setProposals] = useState<ProposalRef[]>([])
  const [decisions, setDecisions] = useState<PolicyDecision[]>([])
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Rule creator
  const [showCreate, setShowCreate] = useState(false)
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [action, setAction] = useState<'allow' | 'deny' | 'escalate'>('deny')
  const [severity, setSeverity] = useState<'critical' | 'high' | 'medium' | 'low'>('high')
  const [priority, setPriority] = useState(10)
  const [actionsCsv, setActionsCsv] = useState('modify_workflow')
  const [resourcesCsv, setResourcesCsv] = useState('.github/workflows/**')

  // Evaluation panel
  const [selectedProposalId, setSelectedProposalId] = useState('')
  const [latestDecision, setLatestDecision] = useState<PolicyDecision | null>(null)

  const wsBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''
  const peBase = `${wsBase}/policy-engine`

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    try {
      const [rData, pData, dData, aData] = await Promise.all([
        apiRequest<Paginated<PolicyRule>>(`${peBase}/rules?page_size=50`, opts),
        apiRequest<Paginated<ProposalRef>>(`${wsBase}/action-proposals?page_size=30`, opts),
        apiRequest<Paginated<PolicyDecision>>(`${peBase}/decisions?page_size=20`, opts),
        apiRequest<Paginated<AuditEntry>>(`${peBase}/rules/audit?page_size=20`, opts),
      ])
      setRules(rData.items)
      setProposals(pData.items)
      setDecisions(dData.items)
      setAuditLogs(aData.items)
      setSelectedProposalId((prev) =>
        prev && pData.items.some((p) => p.id === prev) ? prev : (pData.items[0]?.id ?? '')
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load policy engine data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, peBase, wsBase])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const parseCsv = (raw: string) =>
    raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)

  const handleCreateRule = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const created = await apiRequest<PolicyRule>(`${peBase}/rules`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({
          code: code.trim(),
          name: name.trim(),
          action,
          severity,
          priority: Number(priority) || 100,
          conditions: {
            actions: parseCsv(actionsCsv),
            resources: parseCsv(resourcesCsv),
          },
          is_enabled: true,
        }),
      })
      setShowCreate(false)
      setCode('')
      setName('')
      setNotice(`Created policy rule ${created.code} (v${created.version}).`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to create policy rule.')
    } finally {
      setBusy(false)
    }
  }

  const toggleRule = async (rule: PolicyRule) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    try {
      const updated = await apiRequest<PolicyRule>(`${peBase}/rules/${rule.id}`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'PATCH',
        body: JSON.stringify({ is_enabled: !rule.is_enabled }),
      })
      setNotice(`Rule ${updated.code} ${updated.is_enabled ? 'enabled' : 'disabled'} (v${updated.version}).`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to update policy rule.')
    }
  }

  const handleEvaluate = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selectedProposalId) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const res = await apiRequest<PolicyDecision>(
        `${peBase}/evaluate/proposals/${selectedProposalId}`,
        { accessToken, workspaceId: activeWorkspace.id, method: 'POST' }
      )
      setLatestDecision(res)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Policy evaluation failed.')
    } finally {
      setBusy(false)
    }
  }

  const activeCount = rules.filter((r) => r.is_enabled).length

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Deterministic Policy Engine
          </h1>
          <p className="text-sm text-white/60 mt-1">
            Combines contract compatibility, Phase 11 intent verification, risk thresholds, and
            workspace rules (DENY &gt; ESCALATE &gt; ALLOW). Decides only — never executes.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="violet">{activeCount} Enabled</Badge>
          <Button size="sm" variant="secondary" onClick={loadAll} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            {showCreate ? 'Close' : 'New Rule'}
          </Button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-4 py-3 text-xs text-[#f3a6a6]"
        >
          {error}
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="border border-[#55b0ba]/40 bg-[#0f7d72]/20 px-4 py-3 text-xs text-[#7be0d3] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}

      {showCreate && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Create Structured Policy Rule
          </h2>
          <form onSubmit={handleCreateRule} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <input
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="Code (e.g. POL-DENY-WF)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Rule Name"
              className="sm:col-span-2 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <select
              value={action}
              onChange={(e) => setAction(e.target.value as 'allow' | 'deny' | 'escalate')}
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            >
              <option value="deny">DENY</option>
              <option value="escalate">ESCALATE</option>
              <option value="allow">ALLOW</option>
            </select>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value as 'critical' | 'high' | 'medium' | 'low')}
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            >
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <input
              type="number"
              min={1}
              max={10000}
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value))}
              placeholder="Priority (lower = first)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              value={actionsCsv}
              onChange={(e) => setActionsCsv(e.target.value)}
              placeholder="Actions CSV (e.g. read_issue, add_label)"
              className="sm:col-span-3 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              value={resourcesCsv}
              onChange={(e) => setResourcesCsv(e.target.value)}
              placeholder="Resource globs CSV (optional, e.g. .github/workflows/**)"
              className="sm:col-span-3 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <div className="sm:col-span-3 flex justify-end">
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Validate & Save Rule'}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Deterministic Proposal Evaluator */}
      <Card className="space-y-4">
        <h2 className="text-sm font-semibold text-white">Evaluate Proposal Against Policy</h2>
        <form onSubmit={handleEvaluate} className="flex flex-col sm:flex-row gap-3">
          <select
            value={selectedProposalId}
            onChange={(e) => setSelectedProposalId(e.target.value)}
            className="flex-1 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
          >
            <option value="">Select proposal…</option>
            {proposals.map((p) => (
              <option key={p.id} value={p.id}>
                {p.tool_name} — {p.summary}
              </option>
            ))}
          </select>
          <Button type="submit" size="md" disabled={busy || !selectedProposalId}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            Evaluate Policy
          </Button>
        </form>

        {latestDecision && (
          <div className="border border-white/12 bg-[#00171a] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={verdictVariant(latestDecision.verdict)}>
                  {latestDecision.verdict}
                </Badge>
                <span className="font-mono text-[11px] text-white/65">
                  Contract: {latestDecision.contract_compatibility ?? '—'} · Intent:{' '}
                  {latestDecision.intent_outcome ?? '—'} · Risk: {latestDecision.risk_score}/100
                </span>
              </div>
              <span className="font-mono text-[10px] text-white/40">
                executed: {String(latestDecision.executed)}
              </span>
            </div>
            <p className="text-xs text-white/80">{latestDecision.reason}</p>
            {latestDecision.matched_rules.length > 0 && (
              <div className="text-[11px] font-mono text-[#7ce3ec] space-y-1">
                {latestDecision.matched_rules.map((mr) => (
                  <div key={`${mr.id}-${mr.version}`}>
                    Matched {mr.code} v{mr.version} [{mr.action.toUpperCase()}] (p={mr.priority}):{' '}
                    {mr.detail}
                  </div>
                ))}
              </div>
            )}
            {latestDecision.decision_hash && (
              <div className="text-[10px] font-mono text-white/40 truncate">
                decision_hash: {latestDecision.decision_hash}
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Policy Rules List */}
      <div className="space-y-3">
        <h2 className="text-sm font-semibold text-white">Workspace Policy Rules</h2>
        {loading ? (
          <Card className="py-10 text-center text-xs font-mono text-white/50">
            Loading policy rules from Neon PostgreSQL…
          </Card>
        ) : rules.length === 0 ? (
          <Card className="py-10 text-center space-y-2 border-dashed">
            <p className="text-sm font-semibold text-white">No policy rules in this workspace.</p>
            <p className="text-xs text-white/55">
              Without an explicit ALLOW rule, the engine fails closed to ESCALATE or DENY.
            </p>
          </Card>
        ) : (
          rules.map((rule) => (
            <Card
              key={rule.id}
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            >
              <div className="space-y-1.5 min-w-0">
                <div className="flex flex-wrap items-center gap-2.5">
                  <Shield className="h-4 w-4 text-[#68cad4] shrink-0" />
                  <span className="font-mono text-xs text-white/45">
                    {rule.code} · v{rule.version} · p={rule.priority}
                  </span>
                  <span className="text-sm font-semibold text-white">{rule.name}</span>
                  <Badge variant={verdictVariant(rule.action)}>{rule.action}</Badge>
                </div>
                <div className="font-mono text-[11px] text-[#7ce3ec] pl-6">
                  actions: {(rule.conditions?.actions ?? []).join(', ') || 'any'}
                  {(rule.conditions?.resources ?? []).length > 0
                    ? ` · resources: ${rule.conditions.resources?.join(', ')}`
                    : ''}
                </div>
              </div>

              <button
                type="button"
                aria-pressed={rule.is_enabled}
                aria-label={`${rule.is_enabled ? 'Disable' : 'Enable'} rule ${rule.name}`}
                onClick={() => toggleRule(rule)}
                className={`shrink-0 px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-[0.1em] transition-colors cursor-pointer border ${
                  rule.is_enabled
                    ? 'bg-[#0f7d72]/20 text-[#7be0d3] border-[#25a898]/40'
                    : 'bg-[#00171a] text-white/55 border-white/15 hover:text-white'
                }`}
              >
                {rule.is_enabled ? 'Enabled' : 'Disabled'}
              </button>
            </Card>
          ))
        )}
      </div>

      {/* Immutable Decisions + Policy Audit Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-white">Recent Immutable Decisions</h2>
          {decisions.length === 0 ? (
            <p className="text-xs font-mono text-white/50">No decisions recorded yet.</p>
          ) : (
            <ul className="divide-y divide-white/[0.08]">
              {decisions.map((d) => (
                <li key={d.id} className="py-2.5 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <Badge variant={verdictVariant(d.verdict)}>{d.verdict}</Badge>
                    <span className="font-mono text-[10px] text-white/45">
                      risk {d.risk_score}/100 · {d.contract_compatibility ?? '—'} /{' '}
                      {d.intent_outcome ?? '—'}
                    </span>
                  </div>
                  <p className="text-xs text-white/75 line-clamp-2">{d.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="space-y-3">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-[#68cad4]" />
            <h2 className="text-sm font-semibold text-white">Policy Change Audit Log</h2>
          </div>
          {auditLogs.length === 0 ? (
            <p className="text-xs font-mono text-white/50">No policy mutations recorded yet.</p>
          ) : (
            <ul className="divide-y divide-white/[0.08]">
              {auditLogs.map((a) => (
                <li key={a.id} className="py-2 flex items-center justify-between text-xs">
                  <span className="font-mono text-[#7ce3ec]">
                    {a.rule_code} v{a.rule_version}
                  </span>
                  <span className="uppercase text-[10px] tracking-[0.1em] text-white/60">
                    {a.event_type}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}
