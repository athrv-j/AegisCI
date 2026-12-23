import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  CheckCircle2,
  Loader2,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface GatewayStatus {
  execution_enabled: boolean
  default_mode: string
  github_writes_enabled: boolean
  allowed_actions: string[]
  allowed_targets: string[]
  max_timeout_seconds: number
  max_retries: number
  decision_max_age_seconds: number
  registered_executors: { name: string; dry_run_only: boolean }[]
  states: string[]
  alternate_path_notes: string[]
}

interface ProposalRef {
  id: string
  tool_name: string
  target_path: string | null
  summary: string
}

interface GateCheck {
  gate: string
  passed: boolean
  detail: string
  checked_at: string
}

interface ExecutionEvent {
  id: string
  from_state: string | null
  to_state: string
  reason: string
  created_at: string
}

interface ExecutionAttempt {
  id: string
  proposal_id: string
  contract_version_id: string | null
  verification_id: string | null
  decision_id: string | null
  simulation_run_id: string | null
  approval_request_id: string | null
  mode: 'dry_run' | 'live' | string
  state: string
  idempotency_key: string
  executor_name: string
  action_type: string
  target_resource: string | null
  gate_checks: GateCheck[]
  timeout_seconds: number
  max_retries: number
  attempts_count: number
  executor_confirmed: boolean
  outcome_summary: string | null
  error_code: string | null
  error_detail: string | null
  result: Record<string, unknown>
  created_at: string
  replayed?: boolean
  events: ExecutionEvent[]
}

interface Paginated<T> {
  items: T[]
  total: number
}

function stateVariant(s: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (s === 'SUCCEEDED' || s === 'READY') return 'verified'
  if (s === 'DENIED' || s === 'FAILED') return 'blocked'
  if (s === 'ESCALATED' || s === 'UNKNOWN' || s === 'EXECUTING' || s === 'VALIDATING') return 'review'
  return 'neutral'
}

export function ExecutionGatewayPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [gwStatus, setGwStatus] = useState<GatewayStatus | null>(null)
  const [proposals, setProposals] = useState<ProposalRef[]>([])
  const [attempts, setAttempts] = useState<ExecutionAttempt[]>([])
  const [selected, setSelected] = useState<ExecutionAttempt | null>(null)
  const [selectedEvents, setSelectedEvents] = useState<ExecutionEvent[]>([])

  const [selectedProposalId, setSelectedProposalId] = useState('')
  const [idempotencyKey, setIdempotencyKey] = useState('')
  const [stateFilter, setStateFilter] = useState('')
  const [modeFilter, setModeFilter] = useState('')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const wsBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''
  const execBase = `${wsBase}/executions`

  const generateKey = () => `exec-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    const params = new URLSearchParams({ page_size: '30' })
    if (stateFilter) params.set('state', stateFilter)
    if (modeFilter) params.set('mode', modeFilter)
    try {
      const [statusData, propData, attData] = await Promise.all([
        apiRequest<GatewayStatus>(`${execBase}/status`, opts),
        apiRequest<Paginated<ProposalRef>>(`${wsBase}/action-proposals?page_size=50`, opts),
        apiRequest<Paginated<ExecutionAttempt>>(`${execBase}/attempts?${params.toString()}`, opts),
      ])
      setGwStatus(statusData)
      setProposals(propData.items)
      setAttempts(attData.items)
      setSelectedProposalId((prev) =>
        prev && propData.items.some((p) => p.id === prev) ? prev : (propData.items[0]?.id ?? '')
      )
      setSelected((prev) => {
        if (prev) {
          const match = attData.items.find((a) => a.id === prev.id)
          if (match) return match
        }
        return attData.items[0] ?? null
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load execution gateway data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, execBase, wsBase, stateFilter, modeFilter])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const loadTimeline = useCallback(
    async (attemptId: string) => {
      if (!activeWorkspace || !accessToken) return
      try {
        const events = await apiRequest<ExecutionEvent[]>(
          `${execBase}/attempts/${attemptId}/timeline`,
          { accessToken, workspaceId: activeWorkspace.id }
        )
        setSelectedEvents(events)
      } catch {
        setSelectedEvents([])
      }
    },
    [activeWorkspace, accessToken, execBase]
  )

  useEffect(() => {
    if (selected?.id) {
      void loadTimeline(selected.id)
    }
  }, [selected?.id, loadTimeline])

  const handleDryRun = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selectedProposalId) return
    setError('')
    setNotice('')
    setBusy(true)
    const key = idempotencyKey.trim() || generateKey()
    try {
      const res = await apiRequest<ExecutionAttempt>(
        `${execBase}/dry-run/proposals/${selectedProposalId}`,
        {
          accessToken,
          workspaceId: activeWorkspace.id,
          method: 'POST',
          body: JSON.stringify({ idempotency_key: key }),
        }
      )
      setSelected(res)
      setSelectedEvents(res.events)
      setIdempotencyKey('')
      setNotice(
        res.replayed
          ? `Returned idempotent dry-run result (${res.state}).`
          : `Dry-run completed (${res.state}). Zero real systems were modified.`
      )
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Dry-run failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleLiveExecute = async () => {
    if (!activeWorkspace || !accessToken || !selectedProposalId || !gwStatus?.execution_enabled) {
      return
    }
    setError('')
    setNotice('')
    setBusy(true)
    const key = idempotencyKey.trim() || generateKey()
    try {
      const res = await apiRequest<ExecutionAttempt>(
        `${execBase}/execute/proposals/${selectedProposalId}`,
        {
          accessToken,
          workspaceId: activeWorkspace.id,
          method: 'POST',
          body: JSON.stringify({ idempotency_key: key, executor_name: 'sandbox_echo' }),
        }
      )
      setSelected(res)
      setSelectedEvents(res.events)
      setIdempotencyKey('')
      setNotice(`Controlled execution finished with state '${res.state}'.`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Live execution rejected.')
    } finally {
      setBusy(false)
    }
  }

  const liveEnabled = Boolean(gwStatus?.execution_enabled)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Controlled Execution Gateway
          </h1>
          <p className="text-sm text-white/60 mt-1">
            Strict pre-execution boundary enforcing active contract, fresh intent verification,
            policy verdict, Digital Twin simulation, approval, and allowlist re-checks.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={liveEnabled ? 'review' : 'blocked'}>
            {liveEnabled ? 'Live Sandbox Enabled' : 'Real Execution Disabled'}
          </Badge>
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

      {/* Disabled-by-default safety banner */}
      <div
        role="note"
        className="border border-[#d44c4c]/40 bg-[#b83232]/12 px-4 py-3 text-xs text-[#f3a6a6] flex items-start gap-3"
      >
        <Lock className="h-4 w-4 shrink-0 mt-0.5" />
        <div>
          <span className="font-mono uppercase tracking-[0.12em] font-semibold">
            {liveEnabled
              ? 'Controlled Sandbox Mode — GitHub Production Writes Disabled'
              : 'Real Production Execution Disabled by Default (Dry-Run Only)'}
          </span>
          <p className="text-white/70 mt-0.5">
            Agents cannot invoke executors directly or supply verdicts. GitHub production writes
            are intentionally absent in Phase 15. Any timeout or unconfirmed return resolves safely
            to <span className="font-mono text-[#f6dfa8]">UNKNOWN</span>.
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

      {/* Execution Preview & Controls */}
      <Card className="space-y-4">
        <div className="flex items-center gap-2">
          <Play className="h-4 w-4 text-[#68cad4]" />
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Execution Preview &amp; Gate Check
          </h2>
        </div>
        {proposals.length === 0 ? (
          <p className="text-xs text-white/50">
            No action proposals exist in this workspace yet. Submit a proposal in Agent Lab first.
          </p>
        ) : (
          <form onSubmit={handleDryRun} className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <select
              value={selectedProposalId}
              onChange={(e) => setSelectedProposalId(e.target.value)}
              className="lg:col-span-5 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Select proposal for execution preview"
            >
              {proposals.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.tool_name} — {p.target_path || '(no path)'} · {p.summary.slice(0, 42)}
                </option>
              ))}
            </select>
            <input
              value={idempotencyKey}
              onChange={(e) => setIdempotencyKey(e.target.value)}
              placeholder="Idempotency key (auto-generated if empty)"
              className="lg:col-span-3 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <div className="lg:col-span-4 flex flex-wrap gap-2 justify-end">
              <Button type="submit" size="sm" variant="secondary" disabled={busy || !selectedProposalId}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Run Dry-Run'}
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={handleLiveExecute}
                disabled={busy || !selectedProposalId || !liveEnabled}
                title={
                  liveEnabled
                    ? 'Invoke allowlisted sandbox executor after full gate re-check'
                    : 'Disabled by default (EXECUTION_ENABLED=false)'
                }
              >
                <Lock className="h-3.5 w-3.5" />
                Live Execute {liveEnabled ? '(Sandbox)' : '(Disabled)'}
              </Button>
            </div>
          </form>
        )}
      </Card>

      {/* Attempt Inspector: Gate Checklist + Status Timeline */}
      {selected && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          <Card className="xl:col-span-7 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                    {selected.action_type}
                  </h2>
                  <Badge variant={stateVariant(selected.state)}>{selected.state}</Badge>
                  <Badge variant="neutral">{selected.mode}</Badge>
                  {selected.replayed && <Badge variant="review">idempotent replay</Badge>}
                </div>
                <p className="font-mono text-[10px] text-white/45 mt-1 break-all">
                  idempotency: {selected.idempotency_key} · executor: {selected.executor_name} ·
                  confirmed: {String(selected.executor_confirmed)}
                </p>
              </div>
              <span className="font-mono text-[10px] text-white/45">
                attempts: {selected.attempts_count}
              </span>
            </div>

            {selected.outcome_summary && (
              <p className="text-xs text-white/80 leading-relaxed">{selected.outcome_summary}</p>
            )}

            <div className="space-y-2">
              <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#87cad1]">
                Pre-Execution Gate Checklist ({selected.gate_checks.length})
              </h3>
              <div className="divide-y divide-white/10 border border-white/10">
                {selected.gate_checks.map((g) => (
                  <div
                    key={g.gate}
                    className="px-3 py-2 flex items-start justify-between gap-3 bg-[#00171a]"
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex items-center gap-2">
                        {g.passed ? (
                          <ShieldCheck className="h-3.5 w-3.5 text-[#68cad4] shrink-0" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 text-[#f3a6a6] shrink-0" />
                        )}
                        <span className="font-mono text-xs text-white">{g.gate}</span>
                      </div>
                      <p className="text-[11px] text-white/60 pl-5">{g.detail}</p>
                    </div>
                    <Badge variant={g.passed ? 'verified' : 'blocked'}>
                      {g.passed ? 'PASS' : 'FAIL'}
                    </Badge>
                  </div>
                ))}
              </div>
            </div>
          </Card>

          <Card className="xl:col-span-5 space-y-4">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-[#68cad4]" />
              <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                State Transition Timeline
              </h2>
            </div>
            {selectedEvents.length === 0 ? (
              <p className="text-xs text-white/50">No state transitions recorded.</p>
            ) : (
              <ol className="relative border-l border-white/15 ml-2 space-y-3 pl-4">
                {selectedEvents.map((ev) => (
                  <li key={ev.id} className="relative">
                    <span className="absolute -left-[21px] top-2 h-2.5 w-2.5 rounded-full bg-[#2f94a0] border border-[#68cad4]" />
                    <div className="border border-white/10 bg-[#00171a] px-3 py-2 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 font-mono text-[11px]">
                          {ev.from_state && (
                            <span className="text-white/40">{ev.from_state} →</span>
                          )}
                          <Badge variant={stateVariant(ev.to_state)}>{ev.to_state}</Badge>
                        </div>
                        <span className="font-mono text-[10px] text-white/40">
                          {new Date(ev.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                      <p className="text-[11px] text-white/70">{ev.reason}</p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      )}

      {/* History */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Execution Attempts ({attempts.length})
          </h2>
          <div className="flex items-center gap-2">
            <select
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter attempts by mode"
            >
              <option value="">All modes</option>
              <option value="dry_run">dry_run</option>
              <option value="live">live</option>
            </select>
            <select
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter attempts by state"
            >
              <option value="">All states</option>
              {(gwStatus?.states ?? []).map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>
        </div>
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-white/50 py-6">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading execution attempts…
          </div>
        ) : attempts.length === 0 ? (
          <p className="text-xs text-white/50 py-4">
            No execution attempts recorded in this workspace yet.
          </p>
        ) : (
          <div className="divide-y divide-white/10">
            {attempts.map((a) => (
              <button
                key={a.id}
                type="button"
                onClick={() => setSelected(a)}
                className={`w-full text-left px-3 py-2.5 transition-colors flex flex-wrap items-center justify-between gap-2 ${
                  selected?.id === a.id
                    ? 'bg-[#0f7d72]/20 border-l-2 border-[#68cad4]'
                    : 'hover:bg-white/5'
                }`}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-white">{a.action_type}</span>
                  <Badge variant={stateVariant(a.state)}>{a.state}</Badge>
                  <Badge variant="neutral">{a.mode}</Badge>
                  <span className="font-mono text-[10px] text-white/45">
                    {a.idempotency_key}
                  </span>
                </div>
                <span className="font-mono text-[10px] text-white/40">
                  {new Date(a.created_at).toLocaleString()}
                </span>
              </button>
            ))}
          </div>
        )}
      </Card>

      {gwStatus && (
        <Card className="space-y-2">
          <h2 className="font-mono text-[11px] uppercase tracking-[0.14em] text-white/55">
            Execution Boundary &amp; Alternate Path Audit
          </h2>
          <ul className="list-disc pl-4 space-y-1 text-xs text-white/65">
            {gwStatus.alternate_path_notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}
