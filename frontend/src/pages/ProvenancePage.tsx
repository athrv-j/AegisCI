import { useCallback, useEffect, useState } from 'react'
import { GitBranch, RefreshCw, ShieldCheck, ShieldAlert, ArrowDown } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface ProvenanceNode {
  id: string
  proposal_id: string
  agent_id: string | null
  parent_record_id: string | null
  root_record_id: string | null
  sequence_number: number
  event_type: string
  correlation_id: string | null
  source_type: string
  source_ref: string
  is_trusted: boolean
  content_sha256: string | null
  attributes_json: Record<string, unknown>
  created_at: string
}

interface DigestVerification {
  record_id: string
  integrity_status: 'verified' | 'mismatch' | 'missing_digest'
  matches: boolean
  note: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

export function ProvenancePage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [events, setEvents] = useState<ProvenanceNode[]>([])
  const [selectedTrace, setSelectedTrace] = useState<ProvenanceNode[]>([])
  const [verifyMap, setVerifyMap] = useState<Record<string, DigestVerification>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const basePath = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}/provenance` : ''

  const loadEvents = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await apiRequest<Paginated<ProvenanceNode>>(`${basePath}?page_size=40`, {
        accessToken,
        workspaceId: activeWorkspace.id,
      })
      setEvents(data.items)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load provenance events.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, basePath])

  useEffect(() => {
    loadEvents()
  }, [loadEvents])

  const loadTrace = async (rootId: string) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    try {
      const trace = await apiRequest<ProvenanceNode[]>(`${basePath}/traces/${rootId}`, {
        accessToken,
        workspaceId: activeWorkspace.id,
      })
      setSelectedTrace(trace)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load provenance trace.')
    }
  }

  const handleVerify = async (recordId: string) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    try {
      const res = await apiRequest<DigestVerification>(`${basePath}/${recordId}/verify`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
      })
      setVerifyMap((prev) => ({ ...prev, [recordId]: res }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Digest verification failed.')
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Provenance Explorer</h1>
          <p className="text-sm text-white/60 mt-1">
            Directed origin and lineage graph recorded in Neon PostgreSQL. SHA-256 checks content
            integrity only — it does not prove external source authenticity or intent.
          </p>
        </div>
        <Button size="sm" variant="secondary" onClick={loadEvents} disabled={loading}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {error && (
        <div role="alert" className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-4 py-3 text-xs text-[#f3a6a6]">
          {error}
        </div>
      )}

      {selectedTrace.length > 0 && (
        <Card className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              Ordered Root Trace ({selectedTrace.length} events)
            </h2>
            <Button size="sm" variant="ghost" onClick={() => setSelectedTrace([])}>
              Close Trace
            </Button>
          </div>
          <div className="space-y-2">
            {selectedTrace.map((node, idx) => {
              const v = verifyMap[node.id]
              return (
                <div key={node.id}>
                  <div className="border border-white/12 bg-[#00171a] p-4 flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-[#7ce3ec]">
                          #{node.sequence_number}
                        </span>
                        <span className="text-sm font-semibold text-white">{node.event_type}</span>
                        <Badge variant={node.is_trusted ? 'verified' : 'review'}>
                          {node.source_type}
                        </Badge>
                      </div>
                      <div className="font-mono text-[11px] text-white/55 truncate">
                        {node.source_ref} · digest:{' '}
                        {node.content_sha256 ? `${node.content_sha256.slice(0, 14)}…` : 'missing'}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {v && (
                        <Badge variant={v.matches ? 'verified' : 'blocked'}>
                          {v.matches ? (
                            <ShieldCheck className="h-3 w-3" />
                          ) : (
                            <ShieldAlert className="h-3 w-3" />
                          )}
                          {v.integrity_status}
                        </Badge>
                      )}
                      <Button size="sm" variant="secondary" onClick={() => handleVerify(node.id)}>
                        Verify Digest
                      </Button>
                    </div>
                  </div>
                  {idx < selectedTrace.length - 1 && (
                    <div className="flex justify-center py-1 text-[#68cad4]/60">
                      <ArrowDown className="h-4 w-4" />
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </Card>
      )}

      <Card className="space-y-3">
        <h2 className="text-sm font-semibold text-white">Recorded Provenance Events</h2>
        {loading ? (
          <p className="text-xs font-mono text-white/50">Loading provenance events…</p>
        ) : events.length === 0 ? (
          <p className="text-xs font-mono text-white/50">
            No provenance events recorded yet. Submit a proposal through AI Agent Lab to capture a
            trace.
          </p>
        ) : (
          <div className="divide-y divide-white/[0.08]">
            {events.map((ev) => {
              const v = verifyMap[ev.id]
              return (
                <div key={ev.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <GitBranch className="h-3.5 w-3.5 text-[#68cad4]" />
                      <span className="font-mono text-xs text-[#7ce3ec]">
                        #{ev.sequence_number}
                      </span>
                      <span className="text-sm font-medium text-white">{ev.event_type}</span>
                      <Badge variant={ev.is_trusted ? 'verified' : 'neutral'}>
                        {ev.source_type}
                      </Badge>
                    </div>
                    <div className="font-mono text-[11px] text-white/50 truncate pl-5">
                      {ev.source_ref} · corr: {ev.correlation_id ?? '—'}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {v && (
                      <Badge variant={v.matches ? 'verified' : 'blocked'}>
                        {v.integrity_status}
                      </Badge>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => handleVerify(ev.id)}>
                      Verify
                    </Button>
                    {ev.root_record_id && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => loadTrace(ev.root_record_id!)}
                      >
                        View Trace
                      </Button>
                    )}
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
