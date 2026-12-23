import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  CheckCircle2,
  Clock,
  Info,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface DecisionRef {
  id: string
  proposal_id: string
  verdict: string
  risk_score: number
  reason: string
}

interface ApprovalEvent {
  id: string
  actor_user_id: string | null
  event_type: string
  from_status: string | null
  to_status: string | null
  note: string
  created_at: string
}

interface ApprovalItem {
  id: string
  decision_id: string
  proposal_id: string | null
  contract_version_id: string | null
  verification_id: string | null
  simulation_run_id: string | null
  requested_by_user_id: string | null
  resolved_by_user_id: string | null
  policy_version_snapshot: string | null
  action_type: string | null
  target_resource: string | null
  requested_parameters: Record<string, unknown>
  evidence_summary: Record<string, unknown>
  binding_sha256: string | null
  binding_verified: boolean | null
  binding_message: string | null
  require_separation_of_duties: boolean
  min_approvers: number
  approvals_count?: number | null
  required_roles: string[]
  idempotency_key: string | null
  status: 'pending' | 'approved' | 'rejected' | 'expired' | 'cancelled' | string
  resolution_note: string | null
  expires_at: string | null
  resolved_at: string | null
  created_at: string
  executed: boolean
  notification_delivery: string
  events: ApprovalEvent[]
}

interface Paginated<T> {
  items: T[]
  total: number
}

function statusVariant(s: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (s === 'approved') return 'verified'
  if (s === 'rejected') return 'blocked'
  if (s === 'pending' || s === 'expired') return 'review'
  return 'neutral'
}

export function ApprovalsPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [decisions, setDecisions] = useState<DecisionRef[]>([])
  const [items, setItems] = useState<ApprovalItem[]>([])
  const [selected, setSelected] = useState<ApprovalItem | null>(null)
  const [statusFilter, setStatusFilter] = useState('')

  // Create form
  const [showCreate, setShowCreate] = useState(false)
  const [selectedDecisionId, setSelectedDecisionId] = useState('')
  const [expiresMinutes, setExpiresMinutes] = useState(60)
  const [createNote, setCreateNote] = useState('')
  const [requireSod, setRequireSod] = useState(true)

  // Review actions
  const [actionNote, setActionNote] = useState('')
  const [rejectReason, setRejectReason] = useState('')
  const [commentText, setCommentText] = useState('')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const wsBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''
  const appBase = `${wsBase}/approvals`

  const loadList = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    const q = statusFilter ? `?page_size=40&status=${encodeURIComponent(statusFilter)}` : '?page_size=40'
    try {
      const [decData, appData] = await Promise.all([
        apiRequest<Paginated<DecisionRef>>(`${wsBase}/policy-engine/decisions?page_size=40`, opts),
        apiRequest<Paginated<ApprovalItem>>(`${appBase}${q}`, opts),
      ])
      setDecisions(decData.items)
      setItems(appData.items)
      setSelectedDecisionId((prev) =>
        prev && decData.items.some((d) => d.id === prev) ? prev : (decData.items[0]?.id ?? '')
      )
      setSelected((prev) => {
        if (prev && appData.items.some((a) => a.id === prev.id)) return prev
        return appData.items[0] ?? null
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load approval requests.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, wsBase, appBase, statusFilter])

  const loadDetail = useCallback(
    async (approvalId: string) => {
      if (!activeWorkspace || !accessToken) return
      try {
        const detail = await apiRequest<ApprovalItem>(`${appBase}/${approvalId}`, {
          accessToken,
          workspaceId: activeWorkspace.id,
        })
        setSelected(detail)
      } catch (err) {
        setError(err instanceof ApiError ? err.message : 'Unable to load approval details.')
      }
    },
    [activeWorkspace, accessToken, appBase]
  )

  useEffect(() => {
    void loadList()
  }, [loadList])

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selectedDecisionId) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const created = await apiRequest<ApprovalItem>(appBase, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({
          decision_id: selectedDecisionId,
          expires_in_minutes: Number(expiresMinutes) || 60,
          note: createNote.trim() || null,
          idempotency_key: `appr-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          require_separation_of_duties: requireSod,
        }),
      })
      setShowCreate(false)
      setCreateNote('')
      setSelected(created)
      setNotice('Approval request created (in-app status only — no external notification sent).')
      await loadList()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to create approval request.')
    } finally {
      setBusy(false)
    }
  }

  const runAction = async (
    kind: 'approve' | 'reject' | 'cancel' | 'expire',
    body: Record<string, unknown>,
    successMsg: string | ((updated: ApprovalItem) => string)
  ) => {
    if (!activeWorkspace || !accessToken || !selected) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const updated = await apiRequest<ApprovalItem>(`${appBase}/${selected.id}/${kind}`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify(body),
      })
      setSelected(updated)
      setActionNote('')
      setRejectReason('')
      setNotice(typeof successMsg === 'string' ? successMsg : successMsg(updated))
      await loadList()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Unable to ${kind} approval request.`)
    } finally {
      setBusy(false)
    }
  }

  const handleComment = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selected || commentText.trim().length < 2) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await apiRequest<ApprovalEvent>(`${appBase}/${selected.id}/comments`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({ comment: commentText.trim() }),
      })
      setCommentText('')
      await loadDetail(selected.id)
      setNotice('Comment added to audit history.')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to add comment.')
    } finally {
      setBusy(false)
    }
  }

  const pendingCount = items.filter((i) => i.status === 'pending').length

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Approval Center</h1>
          <p className="text-sm text-white/60 mt-1">
            Secure human review workflow for escalated actions. Enforces immutable payload binding,
            RBAC, separation of duties, expiry, and mandatory rejection reasons.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="review">{pendingCount} Pending</Badge>
          <Button size="sm" variant="secondary" onClick={loadList} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            {showCreate ? 'Close' : 'New Request'}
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
            In-App Status Only — Approval Is Not Execution
          </span>
          <p className="text-white/65 mt-0.5">
            No email or Slack notifications are delivered without a real configured integration.
            Approving a request does NOT execute any action; Phase 15 re-checks all security gates
            and binding hashes before execution.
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

      {showCreate && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Create Bound Approval Request
          </h2>
          {decisions.length === 0 ? (
            <p className="text-xs text-white/50">
              No policy decisions exist in this workspace yet. Evaluate a proposal in Policy Engine first.
            </p>
          ) : (
            <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-12 gap-3">
              <select
                value={selectedDecisionId}
                onChange={(e) => setSelectedDecisionId(e.target.value)}
                className="sm:col-span-6 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                aria-label="Select policy decision"
              >
                {decisions.map((d) => (
                  <option key={d.id} value={d.id}>
                    [{d.verdict.toUpperCase()}] risk={d.risk_score} · {d.reason.slice(0, 56)}
                  </option>
                ))}
              </select>
              <input
                type="number"
                min={1}
                max={43200}
                value={expiresMinutes}
                onChange={(e) => setExpiresMinutes(Number(e.target.value))}
                className="sm:col-span-2 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                aria-label="Expiry in minutes"
              />
              <label className="sm:col-span-4 flex items-center gap-2 text-xs text-white/75 px-2">
                <input
                  type="checkbox"
                  checked={requireSod}
                  onChange={(e) => setRequireSod(e.target.checked)}
                />
                Enforce separation of duties (blocks self-approval)
              </label>
              <input
                value={createNote}
                onChange={(e) => setCreateNote(e.target.value)}
                placeholder="Context note for reviewer (optional)"
                className="sm:col-span-10 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              />
              <div className="sm:col-span-2 flex justify-end">
                <Button type="submit" size="sm" disabled={busy || !selectedDecisionId} className="w-full">
                  {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Submit'}
                </Button>
              </div>
            </form>
          )}
        </Card>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Queue */}
        <Card className="xl:col-span-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Requests ({items.length})
            </h2>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter approvals by status"
            >
              <option value="">All statuses</option>
              <option value="pending">pending</option>
              <option value="approved">approved</option>
              <option value="rejected">rejected</option>
              <option value="expired">expired</option>
              <option value="cancelled">cancelled</option>
            </select>
          </div>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading approval requests…
            </div>
          ) : items.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No approval requests recorded in this workspace yet.
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {items.map((item) => {
                const active = selected?.id === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => void loadDetail(item.id)}
                    className={`w-full text-left px-3 py-2.5 transition-colors space-y-1 ${
                      active ? 'bg-[#0f7d72]/20 border-l-2 border-[#68cad4]' : 'hover:bg-white/5'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs text-white">
                        {item.action_type ?? 'action'}
                      </span>
                      <Badge variant={statusVariant(item.status)}>{item.status}</Badge>
                    </div>
                    <div className="font-mono text-[10px] text-white/45 truncate">
                      {item.target_resource ?? '(no target)'} · SoD:{' '}
                      {item.require_separation_of_duties ? 'ON' : 'OFF'}
                    </div>
                    <div className="font-mono text-[10px] text-white/40 flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {item.expires_at ? `exp: ${new Date(item.expires_at).toLocaleString()}` : 'no expiry'}
                    </div>
                  </button>
                )
              })}
            </div>
          )}
        </Card>

        {/* Inspector */}
        <Card className="xl:col-span-7 space-y-5">
          {!selected ? (
            <p className="text-xs text-white/50 py-8">
              Select an approval request to inspect bound evidence, reviewer controls, and audit history.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                      {selected.action_type ?? 'Approval Request'}
                    </h2>
                    <Badge variant={statusVariant(selected.status)}>{selected.status}</Badge>
                    {selected.binding_verified === true && (
                      <Badge variant="verified">binding verified</Badge>
                    )}
                    {selected.binding_verified === false && (
                      <Badge variant="blocked">binding mismatch</Badge>
                    )}
                  </div>
                  <p className="font-mono text-[10px] text-white/45 break-all">
                    binding: {selected.binding_sha256 ? `${selected.binding_sha256.slice(0, 20)}…` : 'none'} ·
                    roles: {selected.required_roles.join(', ')} · SoD:{' '}
                    {String(selected.require_separation_of_duties)}
                  </p>
                </div>
                <span className="font-mono text-[10px] text-white/40">
                  in-app only
                </span>
              </div>

              {selected.binding_message && (
                <div className="flex items-center gap-2 text-xs text-white/70">
                  {selected.binding_verified ? (
                    <ShieldCheck className="h-4 w-4 text-[#68cad4] shrink-0" />
                  ) : (
                    <XCircle className="h-4 w-4 text-[#f3a6a6] shrink-0" />
                  )}
                  <span>{selected.binding_message}</span>
                </div>
              )}

              {/* Evidence summary */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[11px] font-mono">
                <div className="border border-white/10 bg-[#00171a] p-2.5 space-y-1">
                  <div className="text-white/40 uppercase tracking-[0.12em]">Bound Target &amp; Versions</div>
                  <div className="text-white/80 break-all">target: {selected.target_resource ?? 'none'}</div>
                  <div className="text-white/65 truncate">contract_v: {selected.contract_version_id ?? 'none'}</div>
                  <div className="text-white/65 truncate">policy: {selected.policy_version_snapshot ?? 'none'}</div>
                  <div className="text-white/65 truncate">verification: {selected.verification_id ?? 'none'}</div>
                </div>
                <div className="border border-white/10 bg-[#00171a] p-2.5 space-y-1">
                  <div className="text-white/40 uppercase tracking-[0.12em]">Evidence Summary</div>
                  <div className="text-white/80">
                    policy: {String(selected.evidence_summary.policy_verdict ?? 'unknown')} (risk{' '}
                    {String(selected.evidence_summary.risk_score ?? '?')})
                  </div>
                  <div className="text-white/65">
                    intent: {String(selected.evidence_summary.intent_outcome ?? 'unknown')}
                  </div>
                  <div className="text-white/65">
                    contract: {String(selected.evidence_summary.contract_compatibility ?? 'unknown')}
                  </div>
                  <div className="text-white/65">
                    sim: {String(selected.evidence_summary.simulation_status ?? 'none')}
                  </div>
                </div>
              </div>

              <div>
                <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/45 mb-1">
                  Requested Parameters (Bound)
                </div>
                <pre className="border border-white/10 bg-[#00171a] p-2.5 font-mono text-[11px] text-[#9ed9df] overflow-auto max-h-36">
                  {JSON.stringify(selected.requested_parameters ?? {}, null, 2)}
                </pre>
              </div>

              {/* Reviewer actions */}
              {selected.status === 'pending' && (
                <div className="border border-white/10 bg-[#00171a] p-3 space-y-3">
                  <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#87cad1]">
                    Reviewer Decisions
                    {selected.min_approvers > 1 && (
                      <span className="ml-2">
                        {selected.approvals_count ?? '–'} of {selected.min_approvers} approvals
                      </span>
                    )}
                  </div>
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      value={actionNote}
                      onChange={(e) => setActionNote(e.target.value)}
                      placeholder="Optional approval / cancel note"
                      className="flex-1 border border-white/15 bg-[#002125] px-3 py-1.5 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                    />
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void runAction(
                          'approve',
                          { note: actionNote.trim() || null },
                          (updated) =>
                            updated.status === 'approved'
                              ? 'Request approved. Execution still requires Phase 15 gate verification.'
                              : `Approval recorded: ${updated.approvals_count} of ${updated.min_approvers}. Another person must approve too.`
                        )
                      }
                    >
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={busy}
                      onClick={() =>
                        void runAction(
                          'cancel',
                          { reason: actionNote.trim() || null },
                          'Request cancelled.'
                        )
                      }
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={busy}
                      onClick={() =>
                        void runAction(
                          'expire',
                          { reason: actionNote.trim() || null },
                          'Request marked expired.'
                        )
                      }
                    >
                      Expire
                    </Button>
                  </div>
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      value={rejectReason}
                      onChange={(e) => setRejectReason(e.target.value)}
                      placeholder="Mandatory rejection reason (min 3 chars)"
                      className="flex-1 border border-[#d44c4c]/35 bg-[#002125] px-3 py-1.5 text-xs text-white focus:border-[#d44c4c] focus:outline-none"
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={busy || rejectReason.trim().length < 3}
                      onClick={() =>
                        void runAction(
                          'reject',
                          { reason: rejectReason.trim() },
                          'Request rejected and recorded in audit history.'
                        )
                      }
                    >
                      Reject
                    </Button>
                  </div>
                </div>
              )}

              {/* Comment form */}
              <form onSubmit={handleComment} className="flex gap-2">
                <input
                  value={commentText}
                  onChange={(e) => setCommentText(e.target.value)}
                  placeholder="Add review comment to audit history…"
                  className="flex-1 border border-white/15 bg-[#00171a] px-3 py-1.5 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                />
                <Button type="submit" size="sm" variant="secondary" disabled={busy || commentText.trim().length < 2}>
                  <MessageSquare className="h-3.5 w-3.5" />
                  Comment
                </Button>
              </form>

              {/* History timeline */}
              <div className="space-y-2">
                <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/50">
                  Audit History ({selected.events.length})
                </div>
                {selected.events.length === 0 ? (
                  <p className="text-xs text-white/45">No history events recorded.</p>
                ) : (
                  <ol className="relative border-l border-white/15 ml-2 space-y-2.5 pl-4">
                    {selected.events.map((ev) => (
                      <li key={ev.id} className="relative">
                        <span className="absolute -left-[21px] top-2 h-2 w-2 rounded-full bg-[#2f94a0] border border-[#68cad4]" />
                        <div className="border border-white/10 bg-[#00171a] px-3 py-2 space-y-0.5">
                          <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
                            <span className="text-[#87cad1] uppercase">{ev.event_type}</span>
                            <span className="text-white/40">
                              {new Date(ev.created_at).toLocaleString()}
                            </span>
                          </div>
                          <p className="text-xs text-white/75">{ev.note}</p>
                        </div>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  )
}
