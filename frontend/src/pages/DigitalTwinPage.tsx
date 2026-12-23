import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  GitCompare,
  Layers,
  Loader2,
  Play,
  Plus,
  RefreshCw,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface RepositoryRef {
  id: string
  full_name: string
}

interface ProposalRef {
  id: string
  repository_id: string | null
  tool_name: string
  target_path: string | null
  summary: string
}

interface TwinSnapshot {
  id: string
  repository_id: string | null
  name: string
  version: number
  source: string
  completeness: 'complete' | 'partial' | 'stale'
  state_json: Record<string, unknown>
  state_sha256: string
  captured_at: string
  expires_at: string | null
}

interface DiffEntry {
  path: string
  op: string
  before: unknown
  after: unknown
}

interface TwinSimulationRun {
  id: string
  snapshot_id: string | null
  proposal_id: string
  contract_version_id: string | null
  verification_id: string | null
  decision_id: string | null
  status: 'SIMULATED' | 'UNSUPPORTED' | 'REVIEW_REQUIRED' | string
  action_type: string
  snapshot_completeness: string
  uncertainty: string
  before_state: Record<string, unknown>
  after_state: Record<string, unknown>
  diff: DiffEntry[]
  affected_resources: string[]
  consequences: string[]
  assumptions: string[]
  unsupported_effects: string[]
  warnings: string[]
  simulation_hash: string
  is_simulation: boolean
  real_systems_modified: boolean
  created_at: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

const DEFAULT_SNAPSHOT_JSON = JSON.stringify(
  {
    issues: {},
    files: {},
    workflows: {},
    branches: [],
  },
  null,
  2
)

function statusVariant(s: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (s === 'SIMULATED') return 'verified'
  if (s === 'UNSUPPORTED') return 'blocked'
  if (s === 'REVIEW_REQUIRED') return 'review'
  return 'neutral'
}

function completenessVariant(c: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (c === 'complete') return 'verified'
  if (c === 'stale' || c === 'missing') return 'blocked'
  if (c === 'partial') return 'review'
  return 'neutral'
}

function uncertaintyVariant(u: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (u === 'low') return 'verified'
  if (u === 'medium') return 'review'
  if (u === 'high') return 'blocked'
  return 'neutral'
}

function formatJson(value: unknown): string {
  try {
    return JSON.stringify(value ?? null, null, 2)
  } catch {
    return String(value)
  }
}

export function DigitalTwinPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [supportedActions, setSupportedActions] = useState<string[]>([])
  const [snapshots, setSnapshots] = useState<TwinSnapshot[]>([])
  const [repositories, setRepositories] = useState<RepositoryRef[]>([])
  const [proposals, setProposals] = useState<ProposalRef[]>([])
  const [runs, setRuns] = useState<TwinSimulationRun[]>([])
  const [selectedRun, setSelectedRun] = useState<TwinSimulationRun | null>(null)
  const [statusFilter, setStatusFilter] = useState<string>('')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Snapshot creator state
  const [showCreateSnapshot, setShowCreateSnapshot] = useState(false)
  const [snapName, setSnapName] = useState('')
  const [snapRepoId, setSnapRepoId] = useState('')
  const [snapSource, setSnapSource] = useState('manual_synthetic')
  const [snapCompleteness, setSnapCompleteness] = useState<'complete' | 'partial' | 'stale'>('complete')
  const [snapExpiresAt, setSnapExpiresAt] = useState('')
  const [snapStateText, setSnapStateText] = useState(DEFAULT_SNAPSHOT_JSON)

  // Simulation runner state
  const [selectedProposalId, setSelectedProposalId] = useState('')
  const [selectedSnapshotId, setSelectedSnapshotId] = useState('')

  const wsBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}` : ''
  const dtBase = `${wsBase}/digital-twin`

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    const simQuery = statusFilter
      ? `?page_size=30&status=${encodeURIComponent(statusFilter)}`
      : '?page_size=30'
    try {
      const [actionsData, snapData, repoData, propData, runData] = await Promise.all([
        apiRequest<string[]>(`${dtBase}/supported-actions`, opts),
        apiRequest<Paginated<TwinSnapshot>>(`${dtBase}/snapshots?page_size=50`, opts),
        apiRequest<Paginated<RepositoryRef>>(`${wsBase}/repositories?page_size=50`, opts),
        apiRequest<Paginated<ProposalRef>>(`${wsBase}/action-proposals?page_size=50`, opts),
        apiRequest<Paginated<TwinSimulationRun>>(`${dtBase}/simulations${simQuery}`, opts),
      ])
      setSupportedActions(actionsData)
      setSnapshots(snapData.items)
      setRepositories(repoData.items)
      setProposals(propData.items)
      setRuns(runData.items)
      setSelectedProposalId((prev) =>
        prev && propData.items.some((p) => p.id === prev) ? prev : (propData.items[0]?.id ?? '')
      )
      setSelectedSnapshotId((prev) =>
        prev && snapData.items.some((s) => s.id === prev) ? prev : ''
      )
      setSelectedRun((prev) => {
        if (prev) {
          const match = runData.items.find((r) => r.id === prev.id)
          if (match) return match
        }
        return runData.items[0] ?? null
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load Digital Twin data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, dtBase, wsBase, statusFilter])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleCreateSnapshot = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')

    let parsedState: Record<string, unknown>
    try {
      const parsed = JSON.parse(snapStateText)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        setError('Snapshot state JSON must be a JSON object.')
        return
      }
      parsedState = parsed as Record<string, unknown>
    } catch {
      setError('Invalid JSON in snapshot state. Check syntax and try again.')
      return
    }

    setBusy(true)
    try {
      const created = await apiRequest<TwinSnapshot>(`${dtBase}/snapshots`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({
          name: snapName.trim(),
          repository_id: snapRepoId || null,
          source: snapSource.trim() || 'manual_synthetic',
          completeness: snapCompleteness,
          state_json: parsedState,
          expires_at: snapExpiresAt ? new Date(snapExpiresAt).toISOString() : null,
        }),
      })
      setShowCreateSnapshot(false)
      setSnapName('')
      setSnapExpiresAt('')
      setSnapStateText(DEFAULT_SNAPSHOT_JSON)
      setSelectedSnapshotId(created.id)
      setNotice(`Created snapshot "${created.name}" v${created.version}.`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to create snapshot.')
    } finally {
      setBusy(false)
    }
  }

  const handleRunSimulation = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !selectedProposalId) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const res = await apiRequest<TwinSimulationRun>(
        `${dtBase}/simulations/proposals/${selectedProposalId}`,
        {
          accessToken,
          workspaceId: activeWorkspace.id,
          method: 'POST',
          body: JSON.stringify({
            snapshot_id: selectedSnapshotId || null,
          }),
        }
      )
      setSelectedRun(res)
      setNotice(`Simulation complete (${res.status}). No real systems were modified.`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Simulation failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Security Digital Twin
          </h1>
          <p className="text-sm text-white/60 mt-1">
            Deterministic simulation of proposed agent actions against versioned, isolated workspace
            snapshots. Predicts diffs and consequences without touching real repositories.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="violet">{snapshots.length} Snapshots</Badge>
          <Button size="sm" variant="secondary" onClick={loadAll} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowCreateSnapshot((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            {showCreateSnapshot ? 'Close' : 'New Snapshot'}
          </Button>
        </div>
      </div>

      {/* Explicit simulation-only notice */}
      <div
        role="note"
        className="border border-[#68cad4]/35 bg-[#002125] px-4 py-3 text-xs text-[#9ed9df] flex items-start gap-3"
      >
        <FlaskConical className="h-4 w-4 shrink-0 text-[#68cad4] mt-0.5" />
        <div>
          <span className="font-mono uppercase tracking-[0.12em] text-[#68cad4] font-semibold">
            Simulation Only — Not Real-World Execution
          </span>
          <p className="text-white/65 mt-0.5">
            All outputs below are deterministic predictions computed against synthetic or modeled
            snapshots. No GitHub repositories, branches, issues, workflows, or external systems are
            connected or modified.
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

      {/* Supported simulation adapters */}
      {supportedActions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-white/45 mr-1">
            Supported Adapters:
          </span>
          {supportedActions.map((act) => (
            <span
              key={act}
              className="border border-white/10 bg-[#002125] px-2 py-0.5 font-mono text-[11px] text-[#87cad1]"
            >
              {act}
            </span>
          ))}
        </div>
      )}

      {showCreateSnapshot && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Create Versioned Modeled Snapshot
          </h2>
          <form onSubmit={handleCreateSnapshot} className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <input
              required
              minLength={2}
              value={snapName}
              onChange={(e) => setSnapName(e.target.value)}
              placeholder="Snapshot name (e.g. main-model)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <select
              value={snapRepoId}
              onChange={(e) => setSnapRepoId(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            >
              <option value="">Workspace-wide (no specific repository)</option>
              {repositories.map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.full_name}
                </option>
              ))}
            </select>
            <select
              value={snapCompleteness}
              onChange={(e) =>
                setSnapCompleteness(e.target.value as 'complete' | 'partial' | 'stale')
              }
              className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
            >
              <option value="complete">Completeness: complete</option>
              <option value="partial">Completeness: partial</option>
              <option value="stale">Completeness: stale</option>
            </select>
            <input
              value={snapSource}
              onChange={(e) => setSnapSource(e.target.value)}
              placeholder="Source (e.g. manual_synthetic)"
              className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
            />
            <input
              type="datetime-local"
              value={snapExpiresAt}
              onChange={(e) => setSnapExpiresAt(e.target.value)}
              className="sm:col-span-2 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Snapshot expiration timestamp (optional)"
            />
            <div className="sm:col-span-3 space-y-1">
              <label
                htmlFor="twin-snapshot-json"
                className="block font-mono text-[10px] uppercase tracking-[0.14em] text-white/50"
              >
                Modeled State JSON (issues, files, workflows, branches)
              </label>
              <textarea
                id="twin-snapshot-json"
                rows={7}
                value={snapStateText}
                onChange={(e) => setSnapStateText(e.target.value)}
                className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-[#9ed9df] focus:border-[#68cad4] focus:outline-none"
              />
            </div>
            <div className="sm:col-span-3 flex justify-end">
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Save Snapshot'}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Simulation runner */}
      <Card className="space-y-4">
        <div className="flex items-center gap-2">
          <Play className="h-4 w-4 text-[#68cad4]" />
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Run Deterministic Simulation
          </h2>
        </div>
        {proposals.length === 0 ? (
          <p className="text-xs text-white/50">
            No action proposals exist in this workspace yet. Submit a proposal in Agent Lab first.
          </p>
        ) : (
          <form onSubmit={handleRunSimulation} className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <select
              value={selectedProposalId}
              onChange={(e) => setSelectedProposalId(e.target.value)}
              className="md:col-span-5 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Select action proposal"
            >
              {proposals.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.tool_name} — {p.target_path || '(no path)'} · {p.summary.slice(0, 48)}
                </option>
              ))}
            </select>
            <select
              value={selectedSnapshotId}
              onChange={(e) => setSelectedSnapshotId(e.target.value)}
              className="md:col-span-5 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Select snapshot"
            >
              <option value="">Auto-select latest repository snapshot (or missing)</option>
              {snapshots.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} v{s.version} [{s.completeness}] · {s.state_sha256.slice(0, 8)}
                </option>
              ))}
            </select>
            <div className="md:col-span-2 flex justify-end">
              <Button type="submit" size="sm" disabled={busy || !selectedProposalId} className="w-full">
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Simulate'}
              </Button>
            </div>
          </form>
        )}
      </Card>

      {/* Active run inspector */}
      {selectedRun && (
        <Card className="space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-4">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <GitCompare className="h-4 w-4 text-[#68cad4]" />
                <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                  Simulation Result — {selectedRun.action_type}
                </h2>
                <Badge variant={statusVariant(selectedRun.status)}>{selectedRun.status}</Badge>
                <Badge variant={completenessVariant(selectedRun.snapshot_completeness)}>
                  snapshot: {selectedRun.snapshot_completeness}
                </Badge>
                <Badge variant={uncertaintyVariant(selectedRun.uncertainty)}>
                  uncertainty: {selectedRun.uncertainty}
                </Badge>
              </div>
              <p className="font-mono text-[11px] text-white/45 mt-1.5 break-all">
                run: {selectedRun.id} · hash: {selectedRun.simulation_hash.slice(0, 20)}… ·
                real_systems_modified: {String(selectedRun.real_systems_modified)}
              </p>
            </div>
            <span className="font-mono text-[11px] text-white/45">
              {new Date(selectedRun.created_at).toLocaleString()}
            </span>
          </div>

          {/* Traceability links */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[11px] font-mono">
            <div className="border border-white/10 bg-[#00171a] px-3 py-2">
              <div className="text-white/40 uppercase tracking-[0.12em]">Proposal</div>
              <div className="text-white/80 truncate mt-0.5">{selectedRun.proposal_id}</div>
            </div>
            <div className="border border-white/10 bg-[#00171a] px-3 py-2">
              <div className="text-white/40 uppercase tracking-[0.12em]">Contract Version</div>
              <div className="text-white/80 truncate mt-0.5">
                {selectedRun.contract_version_id ?? 'None linked'}
              </div>
            </div>
            <div className="border border-white/10 bg-[#00171a] px-3 py-2">
              <div className="text-white/40 uppercase tracking-[0.12em]">Intent Verification</div>
              <div className="text-white/80 truncate mt-0.5">
                {selectedRun.verification_id ?? 'None linked'}
              </div>
            </div>
            <div className="border border-white/10 bg-[#00171a] px-3 py-2">
              <div className="text-white/40 uppercase tracking-[0.12em]">Policy Decision</div>
              <div className="text-white/80 truncate mt-0.5">
                {selectedRun.decision_id ?? 'None linked'}
              </div>
            </div>
          </div>

          {/* Warnings & unsupported effects */}
          {(selectedRun.warnings.length > 0 || selectedRun.unsupported_effects.length > 0) && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {selectedRun.warnings.length > 0 && (
                <div className="border border-[#e3a338]/35 bg-[#e3a338]/10 p-3 space-y-1.5">
                  <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#f1c46d]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Warnings
                  </div>
                  <ul className="list-disc pl-4 space-y-1 text-xs text-[#f6dfa8]">
                    {selectedRun.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
              {selectedRun.unsupported_effects.length > 0 && (
                <div className="border border-[#d44c4c]/35 bg-[#b83232]/10 p-3 space-y-1.5">
                  <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#f3a6a6]">
                    Unsupported / Unmodeled Effects
                  </div>
                  <ul className="list-disc pl-4 space-y-1 text-xs text-[#f5c0c0]">
                    {selectedRun.unsupported_effects.map((u, i) => (
                      <li key={i}>{u}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Predicted Diff */}
          <div className="space-y-2">
            <h3 className="font-mono text-[11px] uppercase tracking-[0.14em] text-[#87cad1]">
              Predicted State Diff ({selectedRun.diff.length})
            </h3>
            {selectedRun.diff.length === 0 ? (
              <p className="text-xs text-white/50 border border-white/10 bg-[#00171a] px-3 py-2.5">
                No state mutation predicted for this simulation run.
              </p>
            ) : (
              <div className="overflow-x-auto border border-white/10">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#00171a] font-mono text-[10px] uppercase tracking-[0.14em] text-white/50 border-b border-white/10">
                    <tr>
                      <th className="px-3 py-2">Path</th>
                      <th className="px-3 py-2">Op</th>
                      <th className="px-3 py-2">Before</th>
                      <th className="px-3 py-2">After</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/10">
                    {selectedRun.diff.map((d, i) => (
                      <tr key={`${d.path}-${i}`} className="align-top">
                        <td className="px-3 py-2 font-mono text-[#87cad1] whitespace-nowrap">
                          {d.path}
                        </td>
                        <td className="px-3 py-2 font-mono uppercase text-white/75">{d.op}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-white/60 whitespace-pre-wrap break-all">
                          {formatJson(d.before)}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-[#7be0d3] whitespace-pre-wrap break-all">
                          {formatJson(d.after)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Consequences, Affected Resources, Assumptions */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
            <div className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/50">
                Policy-Relevant Consequences
              </div>
              {selectedRun.consequences.length === 0 ? (
                <p className="text-white/40">None recorded.</p>
              ) : (
                <ul className="list-disc pl-4 space-y-1 text-white/75">
                  {selectedRun.consequences.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              )}
            </div>
            <div className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/50">
                Affected Resources
              </div>
              {selectedRun.affected_resources.length === 0 ? (
                <p className="text-white/40">None.</p>
              ) : (
                <ul className="space-y-1 font-mono text-[11px] text-[#87cad1]">
                  {selectedRun.affected_resources.map((r, i) => (
                    <li key={i} className="break-all">
                      {r}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/50">
                Assumptions
              </div>
              <ul className="list-disc pl-4 space-y-1 text-white/65">
                {selectedRun.assumptions.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </div>
          </div>

          {/* Before / After modeled state */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/50">
                Modeled Before State
              </div>
              <pre className="border border-white/10 bg-[#00171a] p-3 font-mono text-[11px] text-white/70 overflow-auto max-h-64">
                {formatJson(selectedRun.before_state)}
              </pre>
            </div>
            <div className="space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                Predicted After State (Simulated)
              </div>
              <pre className="border border-[#68cad4]/25 bg-[#00171a] p-3 font-mono text-[11px] text-[#9ed9df] overflow-auto max-h-64">
                {formatJson(selectedRun.after_state)}
              </pre>
            </div>
          </div>
        </Card>
      )}

      {/* History & Snapshots */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <Card className="xl:col-span-7 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Simulation Runs ({runs.length})
            </h2>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-white/15 bg-[#00171a] px-2.5 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
              aria-label="Filter simulations by status"
            >
              <option value="">All statuses</option>
              <option value="SIMULATED">SIMULATED</option>
              <option value="REVIEW_REQUIRED">REVIEW_REQUIRED</option>
              <option value="UNSUPPORTED">UNSUPPORTED</option>
            </select>
          </div>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading simulation runs…
            </div>
          ) : runs.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No simulation runs recorded in this workspace yet.
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {runs.map((run) => {
                const active = selectedRun?.id === run.id
                return (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => setSelectedRun(run)}
                    className={`w-full text-left px-3 py-2.5 transition-colors flex flex-wrap items-center justify-between gap-2 ${
                      active ? 'bg-[#0f7d72]/20 border-l-2 border-[#68cad4]' : 'hover:bg-white/5'
                    }`}
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-white">{run.action_type}</span>
                        <Badge variant={statusVariant(run.status)}>{run.status}</Badge>
                        <span className="font-mono text-[10px] text-white/45">
                          {run.diff.length} diff{run.diff.length === 1 ? '' : 's'}
                        </span>
                      </div>
                      <div className="font-mono text-[10px] text-white/40 truncate">
                        hash: {run.simulation_hash.slice(0, 16)}… · snapshot:{' '}
                        {run.snapshot_completeness}
                      </div>
                    </div>
                    <span className="font-mono text-[10px] text-white/40 shrink-0">
                      {new Date(run.created_at).toLocaleString()}
                    </span>
                  </button>
                )
              })}
            </div>
          )}
        </Card>

        <Card className="xl:col-span-5 space-y-4">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-[#68cad4]" />
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Workspace Snapshots ({snapshots.length})
            </h2>
          </div>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading snapshots…
            </div>
          ) : snapshots.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No modeled snapshots yet. Create a versioned snapshot to simulate actions against
              concrete repository state.
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {snapshots.map((snap) => (
                <div key={snap.id} className="py-2.5 space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-white">
                      {snap.name}{' '}
                      <span className="font-mono text-[11px] text-[#87cad1]">v{snap.version}</span>
                    </span>
                    <Badge variant={completenessVariant(snap.completeness)}>
                      {snap.completeness}
                    </Badge>
                  </div>
                  <div className="font-mono text-[10px] text-white/45 flex flex-wrap gap-x-3 gap-y-0.5">
                    <span>source: {snap.source}</span>
                    <span>sha256: {snap.state_sha256.slice(0, 12)}…</span>
                  </div>
                  {snap.expires_at && (
                    <div className="font-mono text-[10px] text-white/40">
                      expires: {new Date(snap.expires_at).toLocaleString()}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
