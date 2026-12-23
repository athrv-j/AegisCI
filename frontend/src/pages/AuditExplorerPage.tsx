import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface AuditReceipt {
  id: string
  sequence_number: number
  schema_version: string
  event_type: string
  event_ref_type: string
  event_ref_id: string
  decision_id: string | null
  proposal_id: string | null
  contract_version_id: string | null
  verification_id: string | null
  simulation_run_id: string | null
  approval_request_id: string | null
  execution_attempt_id: string | null
  policy_version_snapshot: string | null
  actor_user_id: string | null
  receipt_hash: string
  previous_receipt_hash: string | null
  envelope: Record<string, unknown>
  audit_status: string
  recorded_at: string
}

interface ChainIssue {
  code: string
  receipt_id?: string
  sequence_number?: number
  detail: string
}

interface ChainReport {
  intact: boolean
  checked_count: number
  from_seq: number | null
  to_seq: number | null
  issues: ChainIssue[]
  head_hash: string | null
  checked_at: string
  dba_immutability_disclaimer: string
  external_anchoring_note: string
  external_anchoring_status: string
}

interface SingleVerifyReport {
  receipt_id: string
  sequence_number: number
  valid: boolean
  stored_hash: string
  recomputed_hash: string
  previous_receipt_hash: string | null
  dba_immutability_disclaimer: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

export function AuditExplorerPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [receipts, setReceipts] = useState<AuditReceipt[]>([])
  const [selected, setSelected] = useState<AuditReceipt | null>(null)
  const [eventTypeFilter, setEventTypeFilter] = useState('')
  const [chainReport, setChainReport] = useState<ChainReport | null>(null)
  const [singleVerify, setSingleVerify] = useState<SingleVerifyReport | null>(null)

  const [loading, setLoading] = useState(true)
  const [verifying, setVerifying] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const auditBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}/audit` : ''

  const loadReceipts = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const params = new URLSearchParams({ page_size: '50' })
    if (eventTypeFilter) params.set('event_type', eventTypeFilter)
    try {
      const data = await apiRequest<Paginated<AuditReceipt>>(
        `${auditBase}/receipts?${params.toString()}`,
        { accessToken, workspaceId: activeWorkspace.id }
      )
      setReceipts(data.items)
      setSelected((prev) => {
        if (prev) {
          const match = data.items.find((r) => r.id === prev.id)
          if (match) return match
        }
        return data.items[0] ?? null
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load audit receipts.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, auditBase, eventTypeFilter])

  useEffect(() => {
    void loadReceipts()
  }, [loadReceipts])

  const handleVerifyChain = async () => {
    if (!activeWorkspace || !accessToken) return
    setVerifying(true)
    setError('')
    setNotice('')
    try {
      const report = await apiRequest<ChainReport>(`${auditBase}/verify-chain`, {
        accessToken,
        workspaceId: activeWorkspace.id,
      })
      setChainReport(report)
      setNotice(
        report.intact
          ? `Chain verification passed across ${report.checked_count} receipt(s).`
          : `Chain verification detected ${report.issues.length} integrity issue(s).`
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to verify audit chain.')
    } finally {
      setVerifying(false)
    }
  }

  const handleVerifySingle = async (receiptId: string) => {
    if (!activeWorkspace || !accessToken) return
    setVerifying(true)
    setError('')
    try {
      const report = await apiRequest<SingleVerifyReport>(
        `${auditBase}/receipts/${receiptId}/verify`,
        { accessToken, workspaceId: activeWorkspace.id }
      )
      setSingleVerify(report)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to verify receipt digest.')
    } finally {
      setVerifying(false)
    }
  }

  const handleExport = async () => {
    if (!activeWorkspace || !accessToken) return
    setExporting(true)
    setError('')
    try {
      const bundle = await apiRequest<Record<string, unknown>>(`${auditBase}/export`, {
        accessToken,
        workspaceId: activeWorkspace.id,
      })
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `aegisci-audit-receipts-${activeWorkspace.slug}.json`
      a.click()
      URL.revokeObjectURL(url)
      setNotice('Exported canonical audit receipt bundle (secrets redacted).')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to export audit receipts.')
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Audit Explorer</h1>
          <p className="text-sm text-white/60 mt-1">
            Read-only, hash-linked audit receipts for policy decisions, approvals, and execution
            attempts with canonical SHA-256 verification.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={loadReceipts} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
          <Button size="sm" variant="secondary" onClick={handleVerifyChain} disabled={verifying}>
            {verifying ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ShieldCheck className="h-3.5 w-3.5" />
            )}
            Verify Chain
          </Button>
          <Button size="sm" onClick={handleExport} disabled={exporting || receipts.length === 0}>
            {exporting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            Export JSON
          </Button>
        </div>
      </div>

      {/* Explicit DBA immutability disclaimer */}
      <div
        role="note"
        className="border border-[#e3a338]/35 bg-[#e3a338]/10 px-4 py-3 text-xs text-[#f6dfa8] flex items-start gap-3"
      >
        <AlertTriangle className="h-4 w-4 shrink-0 text-[#f1c46d] mt-0.5" />
        <div>
          <span className="font-mono uppercase tracking-[0.12em] font-semibold">
            Tamper-Evident Database Hash Chain — Not DBA-Immutable
          </span>
          <p className="text-[#f6dfa8]/80 mt-0.5">
            SHA-256 hash chaining detects missing, reordered, or altered records from ordinary
            application paths, but a privileged database administrator can rewrite the full chain.
            External anchoring (WORM storage / transparency log) is documented future hardening and
            is not yet implemented.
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

      {/* Chain verification result */}
      {chainReport && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              {chainReport.intact ? (
                <ShieldCheck className="h-4 w-4 text-[#68cad4]" />
              ) : (
                <XCircle className="h-4 w-4 text-[#f3a6a6]" />
              )}
              <span className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                Chain Verification Result
              </span>
              <Badge variant={chainReport.intact ? 'verified' : 'blocked'}>
                {chainReport.intact ? 'INTACT' : 'INTEGRITY ISSUES FOUND'}
              </Badge>
            </div>
            <span className="font-mono text-[11px] text-white/50">
              checked: {chainReport.checked_count} · external anchoring:{' '}
              {chainReport.external_anchoring_status}
            </span>
          </div>
          {chainReport.head_hash && (
            <div className="font-mono text-[10px] text-white/45 break-all">
              head_hash: {chainReport.head_hash}
            </div>
          )}
          {chainReport.issues.length > 0 && (
            <ul className="space-y-1.5 border-t border-white/10 pt-2">
              {chainReport.issues.map((iss, i) => (
                <li
                  key={`${iss.code}-${i}`}
                  className="border border-[#d44c4c]/35 bg-[#b83232]/12 px-3 py-2 text-xs text-[#f3a6a6]"
                >
                  <span className="font-mono font-semibold">{iss.code}</span>
                  {iss.sequence_number !== undefined && ` (seq #${iss.sequence_number})`}:{' '}
                  {iss.detail}
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Receipts list */}
        <Card className="xl:col-span-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Receipts ({receipts.length})
            </h2>
            <select
              value={eventTypeFilter}
              onChange={(e) => setEventTypeFilter(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter receipts by event type"
            >
              <option value="">All event types</option>
              <option value="policy_decision">policy_decision</option>
              <option value="approval_created">approval_created</option>
              <option value="approval_recorded">approval_recorded</option>
              <option value="approval_approved">approval_approved</option>
              <option value="approval_rejected">approval_rejected</option>
              <option value="approval_cancelled">approval_cancelled</option>
              <option value="approval_expired">approval_expired</option>
              <option value="execution_completed">execution_completed</option>
            </select>
          </div>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading receipts…
            </div>
          ) : receipts.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No audit receipts recorded in this workspace yet. Evaluate a policy decision, review
              an approval, or run an execution dry-run to generate hash-linked receipts.
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {receipts.map((r) => {
                const active = selected?.id === r.id
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      setSelected(r)
                      setSingleVerify(null)
                    }}
                    className={`w-full text-left px-3 py-2.5 transition-colors flex flex-wrap items-center justify-between gap-2 ${
                      active ? 'bg-[#0f7d72]/20 border-l-2 border-[#68cad4]' : 'hover:bg-white/5'
                    }`}
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-[#87cad1]">
                          #{r.sequence_number}
                        </span>
                        <span className="font-mono text-xs text-white">{r.event_type}</span>
                        <Badge variant="verified">{r.audit_status}</Badge>
                      </div>
                      <div className="font-mono text-[10px] text-white/40 truncate">
                        hash: {r.receipt_hash.slice(0, 18)}…
                      </div>
                    </div>
                    <span className="font-mono text-[10px] text-white/40">
                      {new Date(r.recorded_at).toLocaleString()}
                    </span>
                  </button>
                )
              })}
            </div>
          )}
        </Card>

        {/* Detail inspector */}
        <Card className="xl:col-span-6 space-y-4">
          {!selected ? (
            <p className="text-xs text-white/50 py-8">
              Select a receipt to inspect its canonical envelope, linked references, and SHA-256
              hash link.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-white/10 pb-3">
                <div>
                  <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                    Receipt #{selected.sequence_number} — {selected.event_type}
                  </h2>
                  <p className="font-mono text-[10px] text-white/45 mt-1">
                    schema v{selected.schema_version} · ref: {selected.event_ref_type}:
                    {selected.event_ref_id.slice(0, 12)}…
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={verifying}
                  onClick={() => void handleVerifySingle(selected.id)}
                >
                  Verify Digest
                </Button>
              </div>

              {singleVerify && singleVerify.receipt_id === selected.id && (
                <div
                  className={`border px-3 py-2 text-xs ${
                    singleVerify.valid
                      ? 'border-[#55b0ba]/40 bg-[#0f7d72]/15 text-[#7be0d3]'
                      : 'border-[#d44c4c]/40 bg-[#b83232]/15 text-[#f3a6a6]'
                  }`}
                >
                  {singleVerify.valid
                    ? 'Digest verified: recomputed canonical SHA-256 matches stored receipt_hash.'
                    : 'Digest mismatch: stored receipt content appears altered.'}
                </div>
              )}

              <div className="space-y-2 font-mono text-[10px]">
                <div className="border border-white/10 bg-[#00171a] px-3 py-2 break-all">
                  <div className="text-white/40 uppercase">receipt_hash</div>
                  <div className="text-[#87cad1] mt-0.5">{selected.receipt_hash}</div>
                </div>
                <div className="border border-white/10 bg-[#00171a] px-3 py-2 break-all">
                  <div className="text-white/40 uppercase">previous_receipt_hash</div>
                  <div className="text-white/70 mt-0.5">
                    {selected.previous_receipt_hash ?? 'null (genesis receipt)'}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 font-mono text-[10px]">
                {[
                  ['proposal_id', selected.proposal_id],
                  ['decision_id', selected.decision_id],
                  ['contract_version_id', selected.contract_version_id],
                  ['verification_id', selected.verification_id],
                  ['simulation_run_id', selected.simulation_run_id],
                  ['approval_request_id', selected.approval_request_id],
                  ['execution_attempt_id', selected.execution_attempt_id],
                  ['policy_version', selected.policy_version_snapshot],
                ].map(([label, val]) => (
                  <div key={label} className="border border-white/10 bg-[#00171a] px-2.5 py-1.5">
                    <span className="text-white/40">{label}: </span>
                    <span className="text-white/80 break-all">{val ?? '—'}</span>
                  </div>
                ))}
              </div>

              <div>
                <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/45 mb-1">
                  Canonical Envelope (Redacted)
                </div>
                <pre className="border border-white/10 bg-[#00171a] p-3 font-mono text-[11px] text-[#9ed9df] overflow-auto max-h-60">
                  {JSON.stringify(selected.envelope ?? {}, null, 2)}
                </pre>
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  )
}
