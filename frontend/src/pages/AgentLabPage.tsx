import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Bot, Play, Plus, Loader2, RefreshCw, KeyRound } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { TriageDemoCard } from '@/components/TriageDemoCard'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface AgentItem {
  id: string
  name: string
  slug: string
  provider: string
  capabilities: string[]
  is_active: boolean
}

interface RepoItem {
  id: string
  full_name: string
}

interface ContractItem {
  id: string
  code: string
  title: string
  status: string
}

interface EvaluationItem {
  proposal_id: string
  action_type: string
  target_resource: string | null
  outcome: 'PERMITTED' | 'DENIED' | 'APPROVAL_REQUIRED' | 'INVALID_PROPOSAL' | 'NO_VALID_CONTRACT'
  reason: string
  executed: boolean
}

interface ProposalItem {
  id: string
  tool_name: string
  target_path: string | null
  summary: string
  status: string
  payload_json: {
    outcome?: string
    reason?: string
    executed?: boolean
  }
  created_at: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

function outcomeBadgeVariant(outcome: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (outcome === 'PERMITTED' || outcome === 'verified') return 'verified'
  if (outcome === 'DENIED' || outcome === 'NO_VALID_CONTRACT' || outcome === 'blocked') return 'blocked'
  if (outcome === 'APPROVAL_REQUIRED' || outcome === 'escalated') return 'review'
  return 'neutral'
}

export function AgentLabPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [agents, setAgents] = useState<AgentItem[]>([])
  const [repos, setRepos] = useState<RepoItem[]>([])
  const [contracts, setContracts] = useState<ContractItem[]>([])
  const [proposals, setProposals] = useState<ProposalItem[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [issuedKey, setIssuedKey] = useState<string | null>(null)
  const [latestResults, setLatestResults] = useState<EvaluationItem[]>([])
  const [verifyMap, setVerifyMap] = useState<
    Record<
      string,
      {
        outcome: string
        contract_compatibility: string
        provenance_completeness: string
        uncertainty: string
        explanation: string
      }
    >
  >({})

  // Register form
  const [showRegister, setShowRegister] = useState(false)
  const [agentName, setAgentName] = useState('')
  const [agentSlug, setAgentSlug] = useState('')
  const [capsInput, setCapsInput] = useState('read_issue, add_label, modify_workflow')

  // Demo task form
  const [selectedAgentId, setSelectedAgentId] = useState('')
  const [selectedRepoId, setSelectedRepoId] = useState('')
  const [selectedContractId, setSelectedContractId] = useState('')
  const [taskStatement, setTaskStatement] = useState('Analyze issue reports and add triage labels')

  const basePath = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    try {
      const [ag, rp, ct, pr] = await Promise.all([
        apiRequest<Paginated<AgentItem>>(`${basePath}/agents?page_size=50`, opts),
        apiRequest<Paginated<RepoItem>>(`${basePath}/repositories?page_size=50`, opts),
        apiRequest<Paginated<ContractItem>>(`${basePath}/contracts?page_size=50`, opts),
        apiRequest<Paginated<ProposalItem>>(`${basePath}/action-proposals?page_size=20`, opts),
      ])
      setAgents(ag.items)
      setRepos(rp.items)
      setContracts(ct.items)
      setProposals(pr.items)
      setSelectedAgentId((prev) => (prev && ag.items.some((a) => a.id === prev) ? prev : (ag.items[0]?.id ?? '')))
      setSelectedRepoId((prev) => (prev && rp.items.some((r) => r.id === prev) ? prev : (rp.items[0]?.id ?? '')))
      setSelectedContractId((prev) => prev || (ct.items.find((c) => c.status === 'active')?.id ?? ''))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load Agent Adapter data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, basePath])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const handleRegisterAgent = async (e: FormEvent) => {
    e.preventDefault()
    if (!basePath || !accessToken) return
    setError('')
    setIssuedKey(null)
    setBusy(true)
    try {
      const caps = capsInput.split(',').map((s) => s.trim()).filter(Boolean)
      const res = await apiRequest<{ agent: AgentItem; api_key: string }>(
        `${basePath}/agents/register`,
        {
          accessToken,
          workspaceId: activeWorkspace?.id,
          method: 'POST',
          body: JSON.stringify({
            name: agentName.trim(),
            slug: agentSlug.trim().toLowerCase(),
            provider: 'offline-demo',
            capabilities: caps,
          }),
        }
      )
      setIssuedKey(res.api_key)
      setAgentName('')
      setAgentSlug('')
      setShowRegister(false)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to register agent.')
    } finally {
      setBusy(false)
    }
  }

  const handleToggleAgent = async (agent: AgentItem) => {
    if (!basePath || !accessToken) return
    setError('')
    try {
      await apiRequest(`${basePath}/agents/${agent.id}`, {
        accessToken,
        workspaceId: activeWorkspace?.id,
        method: 'PATCH',
        body: JSON.stringify({ is_active: !agent.is_active }),
      })
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to update agent status.')
    }
  }

  const handleDemoRun = async (e: FormEvent) => {
    e.preventDefault()
    if (!basePath || !accessToken || !selectedAgentId || !selectedRepoId) {
      setError('Select both a registered agent and a connected repository.')
      return
    }
    setError('')
    setLatestResults([])
    setBusy(true)
    try {
      const results = await apiRequest<EvaluationItem[]>(
        `${basePath}/agents/${selectedAgentId}/demo-run`,
        {
          accessToken,
          workspaceId: activeWorkspace?.id,
          method: 'POST',
          body: JSON.stringify({
            repository_id: selectedRepoId,
            contract_id: selectedContractId || null,
            task_statement: taskStatement.trim(),
          }),
        }
      )
      setLatestResults(results)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Offline demo run failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleVerifyIntent = async (proposalId: string) => {
    if (!basePath || !accessToken) return
    setError('')
    try {
      const res = await apiRequest<{
        outcome: string
        contract_compatibility: string
        provenance_completeness: string
        uncertainty: string
        explanation: string
      }>(`${basePath}/verifications/proposals/${proposalId}`, {
        accessToken,
        workspaceId: activeWorkspace?.id,
        method: 'POST',
      })
      setVerifyMap((prev) => ({ ...prev, [proposalId]: res }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Intent verification failed.')
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">AI Agent Lab</h1>
          <p className="text-sm text-white/60 mt-1">
            Register agents, submit standardized proposals through the gateway, and inspect Intent
            Contract compatibility results (no actions are executed).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={loadAll} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowRegister((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            {showRegister ? 'Close' : 'Register Agent'}
          </Button>
        </div>
      </div>

      {error && (
        <div role="alert" className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-4 py-3 text-xs text-[#f3a6a6]">
          {error}
        </div>
      )}

      {issuedKey && (
        <div role="status" className="border border-[#55b0ba]/45 bg-[#0f7d72]/20 p-4 space-y-1">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.12em] text-[#7be0d3]">
            <KeyRound className="h-4 w-4" />
            One-Time Agent API Key (copy now — will not be shown again)
          </div>
          <code className="block font-mono text-xs text-white break-all">{issuedKey}</code>
        </div>
      )}

      {showRegister && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Register Agent
          </h2>
          <form onSubmit={handleRegisterAgent} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <input
              required
              value={agentName}
              onChange={(e) => setAgentName(e.target.value)}
              placeholder="Agent Name (e.g. Triage Bot)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              required
              value={agentSlug}
              onChange={(e) => setAgentSlug(e.target.value)}
              placeholder="slug (e.g. triage-bot)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              value={capsInput}
              onChange={(e) => setCapsInput(e.target.value)}
              placeholder="Capabilities CSV"
              className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <div className="sm:col-span-3 flex justify-end">
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Register & Issue Key'}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <TriageDemoCard onChanged={loadAll} />

      {/* Registered Agents */}
      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">Registered Agents</h2>
        {loading ? (
          <p className="text-xs font-mono text-white/50">Loading agents…</p>
        ) : agents.length === 0 ? (
          <p className="text-xs font-mono text-white/50">
            No agents registered in this workspace yet.
          </p>
        ) : (
          <div className="divide-y divide-white/[0.08]">
            {agents.map((a) => (
              <div key={a.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-[#68cad4]" />
                    <span className="text-sm font-semibold text-white">{a.name}</span>
                    <span className="font-mono text-xs text-white/45">{a.slug}</span>
                    <Badge variant={a.is_active ? 'verified' : 'blocked'}>
                      {a.is_active ? 'active' : 'disabled'}
                    </Badge>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pl-6">
                    {(a.capabilities ?? []).map((cap) => (
                      <span
                        key={cap}
                        className="font-mono text-[10px] border border-white/15 px-2 py-0.5 text-white/70"
                      >
                        {cap}
                      </span>
                    ))}
                  </div>
                </div>
                <Button size="sm" variant="secondary" onClick={() => handleToggleAgent(a)}>
                  {a.is_active ? 'Disable' : 'Enable'}
                </Button>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Offline Demo Agent Runner */}
      <Card className="space-y-4">
        <h2 className="text-sm font-semibold text-white">
          Offline Demo Agent — Submit Task Proposals
        </h2>
        <form onSubmit={handleDemoRun} className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <select
            value={selectedAgentId}
            onChange={(e) => setSelectedAgentId(e.target.value)}
            className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
          >
            <option value="">Select agent…</option>
            {agents.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.is_active ? 'active' : 'disabled'})
              </option>
            ))}
          </select>
          <select
            value={selectedRepoId}
            onChange={(e) => setSelectedRepoId(e.target.value)}
            className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
          >
            <option value="">Select repository…</option>
            {repos.map((r) => (
              <option key={r.id} value={r.id}>
                {r.full_name}
              </option>
            ))}
          </select>
          <select
            value={selectedContractId}
            onChange={(e) => setSelectedContractId(e.target.value)}
            className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
          >
            <option value="">Auto-resolve active contract</option>
            {contracts.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} — {c.title} ({c.status})
              </option>
            ))}
          </select>
          <div className="sm:col-span-3 flex flex-col sm:flex-row gap-3">
            <input
              required
              value={taskStatement}
              onChange={(e) => setTaskStatement(e.target.value)}
              placeholder="Describe task (e.g. 'triage issues and add labels' or 'modify workflow')"
              className="flex-1 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <Button type="submit" size="md" disabled={busy || !selectedAgentId || !selectedRepoId}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              Submit Proposal
            </Button>
          </div>
        </form>

        {latestResults.length > 0 && (
          <div className="space-y-2 pt-2 border-t border-white/10">
            {latestResults.map((r) => (
              <div
                key={r.proposal_id}
                className="flex flex-wrap items-center justify-between gap-3 border border-white/12 bg-[#00171a] px-4 py-3 text-xs"
              >
                <div>
                  <span className="font-mono text-[#7ce3ec]">{r.action_type}</span>
                  <span className="text-white/50 ml-2">{r.target_resource ?? '—'}</span>
                  <div className="text-white/65 mt-0.5">{r.reason}</div>
                </div>
                <Badge variant={outcomeBadgeVariant(r.outcome)}>{r.outcome}</Badge>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Live Proposal Feed */}
      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">Live Proposal Feed (Neon PostgreSQL)</h2>
        {proposals.length === 0 ? (
          <p className="text-xs font-mono text-white/50">No proposals submitted yet.</p>
        ) : (
          <div className="divide-y divide-white/[0.08]">
            {proposals.map((p) => {
              const outcome = p.payload_json?.outcome || p.status
              const iv = verifyMap[p.id]
              return (
                <div key={p.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-xs font-mono text-[#7ce3ec]">
                      {p.tool_name}
                      {p.target_path ? ` → ${p.target_path}` : ''}
                    </div>
                    <div className="text-xs text-white/70 truncate">{p.summary}</div>
                    {p.payload_json?.reason && (
                      <div className="text-[11px] text-white/45 mt-0.5">{p.payload_json.reason}</div>
                    )}
                    {iv && (
                      <div className="text-[11px] font-mono text-[#87cad1] mt-1">
                        Intent: <strong>{iv.outcome}</strong> · Contract: {iv.contract_compatibility} ·
                        Provenance: {iv.provenance_completeness} · Uncertainty: {iv.uncertainty}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={outcomeBadgeVariant(outcome)}>{outcome}</Badge>
                    <Button size="sm" variant="secondary" onClick={() => handleVerifyIntent(p.id)}>
                      Verify Intent
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Card>
    </div>
  )
}
