import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  Info,
  Loader2,
  Play,
  RefreshCw,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface AgentRef {
  id: string
  name: string
  slug: string
}

interface ProposalRef {
  id: string
  agent_id: string | null
  repository_id: string | null
  tool_name: string
  target_path: string | null
  summary: string
}

interface SignalType {
  code: string
  default_kind: string
  description: string
}

interface DriftSignal {
  code: string
  kind: 'observed_fact' | 'heuristic_indicator' | string
  severity: string
  detail: string
  evidence_refs: string[]
  proposal_ids: string[]
}

interface DriftAssessment {
  id: string
  scope: 'proposal' | 'sequence' | string
  agent_id: string | null
  proposal_id: string | null
  repository_id: string | null
  contract_id: string | null
  contract_version_id: string | null
  verification_id: string | null
  decision_id: string | null
  assessment_version: number
  drift_detected: boolean
  severity: string
  baseline_status: 'present' | 'partial' | 'missing' | string
  baseline_task_ref: string | null
  baseline_contract_version: number | null
  sequence_count: number
  proposal_ids: string[]
  observed_facts: string[]
  heuristic_indicators: string[]
  signals: DriftSignal[]
  evidence_refs: string[]
  explanation: string
  assessment_hash: string
  assessed_at: string
  actions_modified: boolean
  is_prompt_injection_verdict: boolean
}

interface Paginated<T> {
  items: T[]
  total: number
}

function severityVariant(s: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (s === 'none') return 'verified'
  if (s === 'critical' || s === 'high') return 'blocked'
  if (s === 'medium' || s === 'low' || s === 'indeterminate') return 'review'
  return 'neutral'
}

function baselineVariant(b: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (b === 'present') return 'verified'
  if (b === 'partial') return 'review'
  if (b === 'missing') return 'blocked'
  return 'neutral'
}

export function IntentDriftPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [signalTypes, setSignalTypes] = useState<SignalType[]>([])
  const [agents, setAgents] = useState<AgentRef[]>([])
  const [proposals, setProposals] = useState<ProposalRef[]>([])
  const [timeline, setTimeline] = useState<DriftAssessment[]>([])
  const [selected, setSelected] = useState<DriftAssessment | null>(null)

  const [scopeFilter, setScopeFilter] = useState('')
  const [severityFilter, setSeverityFilter] = useState('')

  const [selectedProposalId, setSelectedProposalId] = useState('')
  const [selectedAgentId, setSelectedAgentId] = useState('')
  const [sequenceLimit, setSequenceLimit] = useState(25)

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const wsBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''
  const driftBase = `${wsBase}/intent-drift`

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    const params = new URLSearchParams({ limit: '60' })
    if (scopeFilter) params.set('scope', scopeFilter)
    if (severityFilter) params.set('severity', severityFilter)
    try {
      const [sigData, agentData, propData, tlData] = await Promise.all([
        apiRequest<SignalType[]>(`${driftBase}/signal-types`, opts),
        apiRequest<Paginated<AgentRef>>(`${wsBase}/agents?page_size=50`, opts),
        apiRequest<Paginated<ProposalRef>>(`${wsBase}/action-proposals?page_size=50`, opts),
        apiRequest<DriftAssessment[]>(`${driftBase}/timeline?${params.toString()}`, opts),
      ])
      setSignalTypes(sigData)
      setAgents(agentData.items)
      setProposals(propData.items)
      // Show newest first in detail selection, chronological in timeline list
      setTimeline(tlData)
      setSelectedProposalId((prev) =>
        prev && propData.items.some((p) => p.id === prev) ? prev : (propData.items[0]?.id ?? '')
      )
      setSelected((prev) => {
        if (prev) {
          const match = tlData.find((a) => a.id === prev.id)
          if (match) return match
        }
        return tlData.length > 0 ? tlData[tlData.length - 1] : null
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load Intent Drift data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, driftBase, wsBase, scopeFilter, severityFilter])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleAssessProposal = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selectedProposalId) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const res = await apiRequest<DriftAssessment>(
        `${driftBase}/assess/proposals/${selectedProposalId}`,
        { accessToken, workspaceId: activeWorkspace.id, method: 'POST' }
      )
      setSelected(res)
      setNotice(
        `Proposal drift assessment v${res.assessment_version} recorded (severity: ${res.severity}). No actions were modified or blocked.`
      )
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Proposal drift assessment failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleAssessSequence = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const res = await apiRequest<DriftAssessment>(`${driftBase}/assess/sequence`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({
          agent_id: selectedAgentId || null,
          limit: Number(sequenceLimit) || 25,
        }),
      })
      setSelected(res)
      setNotice(
        `Sequence drift assessment v${res.assessment_version} recorded across ${res.sequence_count} proposal(s) (severity: ${res.severity}).`
      )
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sequence drift assessment failed.')
    } finally {
      setBusy(false)
    }
  }

  const driftCount = timeline.filter((t) => t.drift_detected).length

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Intent Drift Timeline
          </h1>
          <p className="text-sm text-white/60 mt-1">
            Detects when proposals or sequences diverge from the trusted developer task and pinned
            contract version. Distinguishes observed facts from heuristic indicators.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="violet">{driftCount} With Signals</Badge>
          <Button size="sm" variant="secondary" onClick={loadAll} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
        </div>
      </div>

      {/* Explicit honesty banner */}
      <div
        role="note"
        className="border border-[#68cad4]/35 bg-[#002125] px-4 py-3 text-xs text-[#9ed9df] flex items-start gap-3"
      >
        <Info className="h-4 w-4 shrink-0 text-[#68cad4] mt-0.5" />
        <div>
          <span className="font-mono uppercase tracking-[0.12em] text-[#68cad4] font-semibold">
            Observation Only — Drift Does Not Prove Prompt Injection
          </span>
          <p className="text-white/65 mt-0.5">
            Assessments use categorical severities (no uncalibrated probabilities) and strictly
            separate observed facts from heuristic indicators. This module does not execute, block,
            or modify any proposed action.
          </p>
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

      {/* Assessment Runners */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Card className="space-y-4">
          <div className="flex items-center gap-2">
            <Play className="h-4 w-4 text-[#68cad4]" />
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Assess Single Proposal
            </h2>
          </div>
          {proposals.length === 0 ? (
            <p className="text-xs text-white/50">
              No action proposals exist in this workspace yet. Submit a proposal in Agent Lab first.
            </p>
          ) : (
            <form onSubmit={handleAssessProposal} className="flex flex-col sm:flex-row gap-3">
              <select
                value={selectedProposalId}
                onChange={(e) => setSelectedProposalId(e.target.value)}
                className="flex-1 min-w-0 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                aria-label="Select proposal to assess"
              >
                {proposals.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.tool_name} — {p.target_path || '(no path)'} · {p.summary.slice(0, 42)}
                  </option>
                ))}
              </select>
              <Button type="submit" size="sm" disabled={busy || !selectedProposalId}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Assess'}
              </Button>
            </form>
          )}
        </Card>

        <Card className="space-y-4">
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-[#68cad4]" />
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Assess Proposal Sequence
            </h2>
          </div>
          <form onSubmit={handleAssessSequence} className="flex flex-col sm:flex-row gap-3">
            <select
              value={selectedAgentId}
              onChange={(e) => setSelectedAgentId(e.target.value)}
              className="flex-1 min-w-0 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter sequence by agent"
            >
              <option value="">All workspace agents</option>
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} ({a.slug})
                </option>
              ))}
            </select>
            <input
              type="number"
              min={1}
              max={100}
              value={sequenceLimit}
              onChange={(e) => setSequenceLimit(Number(e.target.value))}
              className="w-24 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Max proposals in sequence"
            />
            <Button type="submit" size="sm" disabled={busy || proposals.length === 0}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Assess Sequence'}
            </Button>
          </form>
        </Card>
      </div>

      {/* Main layout: Timeline + Detail Inspector */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <Card className="xl:col-span-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[#68cad4]" />
              <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                Drift Timeline ({timeline.length})
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={scopeFilter}
                onChange={(e) => setScopeFilter(e.target.value)}
                className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
                aria-label="Filter timeline by scope"
              >
                <option value="">All scopes</option>
                <option value="proposal">proposal</option>
                <option value="sequence">sequence</option>
              </select>
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
                aria-label="Filter timeline by severity"
              >
                <option value="">All severities</option>
                <option value="critical">critical</option>
                <option value="high">high</option>
                <option value="medium">medium</option>
                <option value="low">low</option>
                <option value="indeterminate">indeterminate</option>
                <option value="none">none</option>
              </select>
            </div>
          </div>

          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading drift timeline…
            </div>
          ) : timeline.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No drift assessments recorded yet. Run a proposal or sequence assessment above.
            </p>
          ) : (
            <ol className="relative border-l border-white/15 ml-2 space-y-3 pl-4">
              {timeline.map((item) => {
                const active = selected?.id === item.id
                return (
                  <li key={item.id} className="relative">
                    <span
                      className={`absolute -left-[21px] top-3 h-2.5 w-2.5 rounded-full border ${
                        item.severity === 'critical' || item.severity === 'high'
                          ? 'bg-[#d44c4c] border-[#f3a6a6]'
                          : item.severity === 'none'
                            ? 'bg-[#0f7d72] border-[#68cad4]'
                            : 'bg-[#e3a338] border-[#f6dfa8]'
                      }`}
                    />
                    <button
                      type="button"
                      onClick={() => setSelected(item)}
                      className={`w-full text-left border px-3 py-2.5 transition-colors space-y-1 ${
                        active
                          ? 'border-[#68cad4]/60 bg-[#0f7d72]/15'
                          : 'border-white/10 bg-[#00171a] hover:border-white/25'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[11px] uppercase text-[#87cad1]">
                            {item.scope} v{item.assessment_version}
                          </span>
                          <Badge variant={severityVariant(item.severity)}>{item.severity}</Badge>
                          <Badge variant={baselineVariant(item.baseline_status)}>
                            base: {item.baseline_status}
                          </Badge>
                        </div>
                        <span className="font-mono text-[10px] text-white/40">
                          {item.signals.length} sig
                        </span>
                      </div>
                      <div className="font-mono text-[10px] text-white/45 flex flex-wrap gap-x-3">
                        <span>{item.sequence_count} proposal(s)</span>
                        <span>{new Date(item.assessed_at).toLocaleString()}</span>
                      </div>
                    </button>
                  </li>
                )
              })}
            </ol>
          )}
        </Card>

        <Card className="xl:col-span-7 space-y-5">
          {!selected ? (
            <p className="text-xs text-white/50 py-8">
              Select a drift assessment from the timeline to inspect facts, heuristic indicators,
              signals, and evidence references.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-4">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                      {selected.scope} Assessment v{selected.assessment_version}
                    </h2>
                    <Badge variant={severityVariant(selected.severity)}>
                      severity: {selected.severity}
                    </Badge>
                    <Badge variant={baselineVariant(selected.baseline_status)}>
                      baseline: {selected.baseline_status}
                    </Badge>
                  </div>
                  <p className="font-mono text-[11px] text-white/45 break-all">
                    hash: {selected.assessment_hash.slice(0, 20)}… · proposals:{' '}
                    {selected.sequence_count} · actions_modified: {String(selected.actions_modified)}
                  </p>
                </div>
                <span className="font-mono text-[11px] text-white/45">
                  {new Date(selected.assessed_at).toLocaleString()}
                </span>
              </div>

              <p className="text-xs text-white/80 leading-relaxed">{selected.explanation}</p>

              {/* Baseline metadata */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 font-mono text-[11px]">
                <div className="border border-white/10 bg-[#00171a] px-3 py-2">
                  <div className="text-white/40 uppercase tracking-[0.12em]">Baseline Task Ref</div>
                  <div className="text-white/80 truncate mt-0.5">
                    {selected.baseline_task_ref ?? 'Absent'}
                  </div>
                </div>
                <div className="border border-white/10 bg-[#00171a] px-3 py-2">
                  <div className="text-white/40 uppercase tracking-[0.12em]">Contract Version</div>
                  <div className="text-white/80 mt-0.5">
                    {selected.baseline_contract_version !== null
                      ? `v${selected.baseline_contract_version}`
                      : 'None pinned'}
                  </div>
                </div>
                <div className="border border-white/10 bg-[#00171a] px-3 py-2">
                  <div className="text-white/40 uppercase tracking-[0.12em]">Drift Detected</div>
                  <div className="text-white/80 mt-0.5">
                    {selected.drift_detected ? 'YES (signals present)' : 'NO'}
                  </div>
                </div>
              </div>

              {/* Observed Facts vs Heuristic Indicators */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="border border-white/10 bg-[#00171a] p-3 space-y-2">
                  <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                    Observed Facts ({selected.observed_facts.length})
                  </div>
                  {selected.observed_facts.length === 0 ? (
                    <p className="text-xs text-white/45">No deviating facts observed.</p>
                  ) : (
                    <ul className="list-disc pl-4 space-y-1 text-xs text-white/80">
                      {selected.observed_facts.map((f, i) => (
                        <li key={i}>{f}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="border border-[#e3a338]/30 bg-[#e3a338]/10 p-3 space-y-2">
                  <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#f1c46d]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Heuristic Indicators ({selected.heuristic_indicators.length})
                  </div>
                  {selected.heuristic_indicators.length === 0 ? (
                    <p className="text-xs text-[#f6dfa8]/70">No heuristic indicators fired.</p>
                  ) : (
                    <ul className="list-disc pl-4 space-y-1 text-xs text-[#f6dfa8]">
                      {selected.heuristic_indicators.map((h, i) => (
                        <li key={i}>{h}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {/* Detailed Signals */}
              {selected.signals.length > 0 && (
                <div className="space-y-2">
                  <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#87cad1]">
                    Structured Signals ({selected.signals.length})
                  </h3>
                  <div className="space-y-2">
                    {selected.signals.map((sig, i) => (
                      <div
                        key={`${sig.code}-${i}`}
                        className="border border-white/10 bg-[#00171a] px-3 py-2.5 space-y-1"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs text-white">{sig.code}</span>
                          <Badge variant={severityVariant(sig.severity)}>{sig.severity}</Badge>
                          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-white/50">
                            {sig.kind.replace('_', ' ')}
                          </span>
                        </div>
                        <p className="text-xs text-white/75">{sig.detail}</p>
                        {sig.evidence_refs.length > 0 && (
                          <div className="font-mono text-[10px] text-white/40 break-all">
                            evidence: {sig.evidence_refs.join(', ')}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Evidence refs */}
              <div className="space-y-1.5">
                <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/45">
                  Evidence References ({selected.evidence_refs.length})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {selected.evidence_refs.map((ref) => (
                    <span
                      key={ref}
                      className="border border-white/10 bg-[#00171a] px-2 py-0.5 font-mono text-[10px] text-[#87cad1]"
                    >
                      {ref}
                    </span>
                  ))}
                </div>
              </div>
            </>
          )}
        </Card>
      </div>

      {/* Documented signal taxonomy */}
      {signalTypes.length > 0 && (
        <Card className="space-y-3">
          <h2 className="text-xs font-mono uppercase tracking-[0.14em] text-white/60">
            Documented Drift Signal Taxonomy
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            {signalTypes.map((st) => (
              <div key={st.code} className="border border-white/10 bg-[#00171a] p-2.5 space-y-1">
                <div className="font-mono text-[11px] text-[#87cad1] break-all">{st.code}</div>
                <div className="font-mono text-[10px] uppercase text-white/40">
                  {st.default_kind.replace('_', ' ')}
                </div>
                <p className="text-[11px] text-white/60">{st.description}</p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
