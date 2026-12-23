import { useCallback, useEffect, useState, type FormEvent } from 'react'
import * as Tabs from '@radix-ui/react-tabs'
import {
  Download,
  FileCode2,
  Play,
  Plus,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  ShieldCheck,
  PauseCircle,
  Ban,
  GitBranch,
  Loader2,
} from 'lucide-react'
import { ContractYamlEditor } from '@/components/ContractYamlEditor'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface ContractVersion {
  id: string
  version_number: number
  status: string
  allowed_actions: string[]
  denied_actions: string[]
  allowed_resources: string[]
  restricted_resources: string[]
  is_immutable: boolean
  content_sha256: string | null
  expires_at: string | null
  validation_result_json: {
    valid?: boolean
    errors?: { field: string; code: string; message: string }[]
    warnings?: { field: string; code: string; message: string }[]
  }
  created_at: string
}

interface IntentContract {
  id: string
  code: string
  title: string
  description: string | null
  task_statement: string | null
  status: 'draft' | 'active' | 'superseded' | 'suspended' | 'expired' | 'revoked'
  max_drift_score: number
  current_version_number: number
  expires_at: string | null
  active_version: ContractVersion | null
  latest_version: ContractVersion | null
}

interface Paginated<T> {
  items: T[]
  total: number
}

interface MatchResult {
  outcome: 'permitted' | 'denied' | 'approval_required'
  reason: string
  version_number: number | null
  checks: { check: string; passed: boolean; detail: string }[]
}

const ACTION_OPTIONS = [
  'read_issue',
  'add_label',
  'remove_label',
  'comment_issue',
  'read_file',
  'write_file',
  'create_branch',
  'create_pull_request',
  'merge_pull_request',
  'modify_workflow',
  'publish_release',
  'run_shell',
  'db_migrate',
  'db_query',
  'modify_secret',
]

const TAB =
  'border-b-2 border-transparent px-1 pb-2 text-xs font-semibold text-white/60 cursor-pointer data-[state=active]:border-[#c49e4c] data-[state=active]:text-white'

function statusBadgeVariant(status: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (status === 'active') return 'verified'
  if (status === 'revoked' || status === 'expired') return 'blocked'
  if (status === 'suspended' || status === 'draft') return 'review'
  return 'neutral'
}

export function ContractStudioPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [contracts, setContracts] = useState<IntentContract[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [versions, setVersions] = useState<ContractVersion[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Create form
  const [showCreate, setShowCreate] = useState(false)
  const [code, setCode] = useState('')
  const [title, setTitle] = useState('')
  const [taskStatement, setTaskStatement] = useState('')
  const [allowedActionsInput, setAllowedActionsInput] = useState('read_issue, add_label')
  const [deniedActionsInput, setDeniedActionsInput] = useState('modify_workflow, publish_release')
  const [allowedResInput, setAllowedResInput] = useState('')
  const [restrictedResInput, setRestrictedResInput] = useState('.github/workflows/**')
  const [expiresAtInput, setExpiresAtInput] = useState('')

  // Compatibility match preview
  const [matchAction, setMatchAction] = useState('read_issue')
  const [matchResource, setMatchResource] = useState('')
  const [matchResult, setMatchResult] = useState<MatchResult | null>(null)

  const selected = contracts.find((c) => c.id === selectedId) ?? contracts[0] ?? null
  const opts = { accessToken, workspaceId: activeWorkspace?.id }
  const basePath = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}/contracts` : ''

  const loadContracts = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await apiRequest<Paginated<IntentContract>>(`${basePath}?page_size=50`, {
        accessToken,
        workspaceId: activeWorkspace.id,
      })
      setContracts(data.items)
      setSelectedId((prev) =>
        prev && data.items.some((c) => c.id === prev) ? prev : (data.items[0]?.id ?? null)
      )
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load intent contracts.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, basePath])

  useEffect(() => {
    loadContracts()
  }, [loadContracts])

  useEffect(() => {
    if (!selected || !basePath || !accessToken) {
      setVersions([])
      return
    }
    let active = true
    apiRequest<ContractVersion[]>(`${basePath}/${selected.id}/versions`, {
      accessToken,
      workspaceId: activeWorkspace?.id,
    })
      .then((list) => {
        if (active) setVersions(list)
      })
      .catch(() => {
        if (active) setVersions([])
      })
    return () => {
      active = false
    }
  }, [selected?.id, basePath, accessToken, activeWorkspace?.id, selected])

  const workspaceId = activeWorkspace?.id
  const call = useCallback(
    <T,>(path: string, payload?: unknown): Promise<T> =>
      apiRequest<T>(`/api/v1/workspaces/${workspaceId}${path}`, {
        accessToken,
        workspaceId,
        ...(payload === undefined ? {} : { method: 'POST', body: JSON.stringify(payload) }),
      }),
    [accessToken, workspaceId]
  )

  const handleSaveYaml = async (yaml: string) => {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const created = await call<IntentContract>('/contracts/import', { yaml })
      setContracts((prev) => [created, ...prev])
      setSelectedId(created.id)
      setShowCreate(false)
      setNotice(`Created draft contract ${created.code}.`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to save the YAML contract.')
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async () => {
    if (!selected) return
    setError('')
    try {
      const { yaml } = await call<{ yaml: string }>(`/contracts/${selected.id}/export`)
      const url = URL.createObjectURL(new Blob([yaml], { type: 'application/yaml' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `${selected.code.toLowerCase()}.yaml`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to export the contract.')
    }
  }

  const parseCsv = (raw: string) =>
    raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault()
    if (!basePath) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const created = await apiRequest<IntentContract>(basePath, {
        ...opts,
        method: 'POST',
        body: JSON.stringify({
          code: code.trim(),
          title: title.trim(),
          task_statement: taskStatement.trim(),
          expires_at: expiresAtInput ? new Date(expiresAtInput).toISOString() : null,
          spec: {
            allowed_actions: parseCsv(allowedActionsInput),
            denied_actions: parseCsv(deniedActionsInput),
            allowed_resources: parseCsv(allowedResInput),
            restricted_resources: parseCsv(restrictedResInput),
          },
        }),
      })
      setContracts((prev) => [created, ...prev])
      setSelectedId(created.id)
      setShowCreate(false)
      setCode('')
      setTitle('')
      setTaskStatement('')
      setNotice(`Created draft contract ${created.code}.`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to create contract.')
    } finally {
      setBusy(false)
    }
  }

  const runAction = async (subpath: string, successLabel: string) => {
    if (!selected || !basePath) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await apiRequest(`${basePath}/${selected.id}/${subpath}`, { ...opts, method: 'POST' })
      await loadContracts()
      setNotice(successLabel)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Contract action failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleCreateVersion = async () => {
    if (!selected || !basePath) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const v = await apiRequest<ContractVersion>(`${basePath}/${selected.id}/versions`, {
        ...opts,
        method: 'POST',
        body: JSON.stringify({}),
      })
      await loadContracts()
      setNotice(`Created draft version v${v.version_number}.`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to create new version.')
    } finally {
      setBusy(false)
    }
  }

  const handleMatch = async (e: FormEvent) => {
    e.preventDefault()
    if (!selected || !basePath) return
    setError('')
    setBusy(true)
    try {
      const res = await apiRequest<MatchResult>(`${basePath}/${selected.id}/match`, {
        ...opts,
        method: 'POST',
        body: JSON.stringify({
          action_type: matchAction,
          resources: matchResource.trim() ? [matchResource.trim()] : [],
          parameters: {},
        }),
      })
      setMatchResult(res)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Match evaluation failed.')
    } finally {
      setBusy(false)
    }
  }

  const latestValidation = selected?.latest_version?.validation_result_json

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Contract Studio</h1>
          <p className="text-sm text-white/60 mt-1">
            Author, validate, version, activate, and test intent contracts in Neon PostgreSQL.
          </p>
        </div>
        <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-3.5 w-3.5" />
          {showCreate ? 'Close Form' : 'New Draft Contract'}
        </Button>
      </div>

      {error && (
        <div role="alert" className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-4 py-3 text-xs text-[#f3a6a6]">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="border border-[#55b0ba]/40 bg-[#0f7d72]/20 px-4 py-3 text-xs text-[#7be0d3]">
          {notice}
        </div>
      )}

      {showCreate && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold text-white uppercase tracking-[0.1em]">
            New Intent Contract (Draft)
          </h2>
          <Tabs.Root defaultValue="form" className="space-y-4">
            <Tabs.List aria-label="How to write the contract" className="flex gap-5 border-b border-white/10">
              <Tabs.Trigger value="form" className={TAB}>
                Form
              </Tabs.Trigger>
              <Tabs.Trigger value="yaml" className={TAB}>
                YAML &amp; templates
              </Tabs.Trigger>
            </Tabs.List>
            <Tabs.Content value="form">
              <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">Code</label>
                  <input
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="CTR-201"
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">Title</label>
                  <input
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Issue Triage Contract"
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="sm:col-span-2 space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Developer Task Statement
                  </label>
                  <textarea
                    required
                    rows={2}
                    value={taskStatement}
                    onChange={(e) => setTaskStatement(e.target.value)}
                    placeholder="Analyze issue reports and add appropriate labels. Do not modify workflows or publish releases."
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Allowed Actions (comma-separated)
                  </label>
                  <input
                    value={allowedActionsInput}
                    onChange={(e) => setAllowedActionsInput(e.target.value)}
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Denied Actions (comma-separated)
                  </label>
                  <input
                    value={deniedActionsInput}
                    onChange={(e) => setDeniedActionsInput(e.target.value)}
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Allowed Resources (optional globs)
                  </label>
                  <input
                    value={allowedResInput}
                    onChange={(e) => setAllowedResInput(e.target.value)}
                    placeholder="src/**, issues/**"
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Restricted Resources (globs)
                  </label>
                  <input
                    value={restrictedResInput}
                    onChange={(e) => setRestrictedResInput(e.target.value)}
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] font-mono uppercase text-white/60">
                    Expires At (optional)
                  </label>
                  <input
                    type="datetime-local"
                    value={expiresAtInput}
                    onChange={(e) => setExpiresAtInput(e.target.value)}
                    className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                </div>
                <div className="flex items-end justify-end">
                  <Button type="submit" size="md" disabled={busy}>
                    {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Save Draft'}
                  </Button>
                </div>
              </form>
            </Tabs.Content>
            <Tabs.Content value="yaml">
              <ContractYamlEditor call={call} busy={busy} onSave={handleSaveYaml} />
            </Tabs.Content>
          </Tabs.Root>
        </Card>
      )}

      {loading ? (
        <Card className="py-12 text-center text-xs font-mono text-white/50">
          Loading intent contracts from Neon PostgreSQL…
        </Card>
      ) : contracts.length === 0 ? (
        <Card className="py-12 text-center space-y-3 border-dashed">
          <p className="text-sm font-semibold text-white">No intent contracts in this workspace.</p>
          <p className="text-xs text-white/55">
            Create your first draft contract to define machine-verifiable agent boundaries.
          </p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-4 space-y-3">
            {contracts.map((c) => {
              const active = c.id === selected?.id
              return (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setSelectedId(c.id)
                    setMatchResult(null)
                  }}
                  className={`w-full text-left border p-4 transition-colors cursor-pointer ${
                    active
                      ? 'border-[#55b0ba] bg-[#2f94a0]/15'
                      : 'border-white/10 bg-[#002125] hover:border-white/25'
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="font-mono text-xs text-[#7ce3ec]">{c.code}</span>
                    <Badge variant={statusBadgeVariant(c.status)}>{c.status}</Badge>
                  </div>
                  <div className="text-sm font-semibold text-white">{c.title}</div>
                  <div className="text-[11px] font-mono text-white/45 mt-1">
                    v{c.current_version_number}
                  </div>
                </button>
              )
            })}
          </div>

          {selected && (
            <div className="lg:col-span-8 space-y-6">
              <Card className="space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-white/10">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <FileCode2 className="h-5 w-5 text-[#68cad4] shrink-0" />
                    <div className="min-w-0">
                      <div className="text-base font-semibold text-white truncate">
                        {selected.title}
                      </div>
                      <div className="text-xs font-mono text-white/50">
                        {selected.code} · v{selected.current_version_number}
                      </div>
                    </div>
                  </div>
                  <Badge variant={statusBadgeVariant(selected.status)}>{selected.status}</Badge>
                </div>

                {selected.task_statement && (
                  <p className="text-sm text-white/80 bg-[#00171a] border border-white/10 p-3.5">
                    {selected.task_statement}
                  </p>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="bg-[#00171a] border border-white/10 p-4">
                    <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#7be0d3] mb-2">
                      Allowed Actions
                    </div>
                    <div className="flex flex-wrap gap-1.5 font-mono text-xs text-white/85">
                      {(selected.latest_version?.allowed_actions ?? []).length === 0 ? (
                        <span className="text-white/40">None</span>
                      ) : (
                        selected.latest_version?.allowed_actions.map((a) => (
                          <span key={a} className="border border-white/15 px-2 py-0.5">{a}</span>
                        ))
                      )}
                    </div>
                  </div>
                  <div className="bg-[#00171a] border border-white/10 p-4">
                    <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#f3a6a6] mb-2">
                      Denied Actions
                    </div>
                    <div className="flex flex-wrap gap-1.5 font-mono text-xs text-white/85">
                      {(selected.latest_version?.denied_actions ?? []).length === 0 ? (
                        <span className="text-white/40">None</span>
                      ) : (
                        selected.latest_version?.denied_actions.map((a) => (
                          <span key={a} className="border border-[#d44c4c]/35 px-2 py-0.5">{a}</span>
                        ))
                      )}
                    </div>
                  </div>
                </div>

                {/* Lifecycle controls */}
                <div className="flex flex-wrap gap-2 pt-2 border-t border-white/10">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy}
                    onClick={() => runAction('validate', 'Validation check completed.')}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Validate
                  </Button>
                  <Button
                    size="sm"
                    disabled={busy || selected.status === 'revoked'}
                    onClick={() => runAction('activate', 'Contract activated and locked immutable.')}
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Activate
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy || selected.status !== 'active'}
                    onClick={() => runAction('suspend', 'Contract suspended.')}
                  >
                    <PauseCircle className="h-3.5 w-3.5" />
                    Suspend
                  </Button>
                  <ConfirmDialog
                    title={`Revoke ${selected.code}?`}
                    description="Agents lose this permission immediately. A revoked contract can never be activated again."
                    confirmLabel="Revoke Contract"
                    onConfirm={() => runAction('revoke', 'Contract permanently revoked.')}
                    trigger={
                      <Button size="sm" variant="danger" disabled={busy || selected.status === 'revoked'}>
                        <Ban className="h-3.5 w-3.5" />
                        Revoke
                      </Button>
                    }
                  />
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={busy || selected.status === 'revoked'}
                    onClick={handleCreateVersion}
                  >
                    <GitBranch className="h-3.5 w-3.5" />
                    New Version
                  </Button>
                  <Button size="sm" variant="ghost" onClick={handleExport}>
                    <Download className="h-3.5 w-3.5" />
                    Export YAML
                  </Button>
                </div>

                {latestValidation?.errors && latestValidation.errors.length > 0 && (
                  <div className="border border-[#d44c4c]/40 bg-[#b83232]/15 p-3.5 space-y-1">
                    <div className="text-[10px] font-bold uppercase tracking-[0.12em] text-[#f3a6a6]">
                      Validation Errors
                    </div>
                    {latestValidation.errors.map((err, i) => (
                      <div key={i} className="text-xs font-mono text-[#f3a6a6]">
                        {err.field}: {err.message}
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              {/* Deterministic Action Compatibility Tester */}
              <Card className="space-y-4">
                <h2 className="text-sm font-semibold text-white">
                  Action Compatibility Check (Server-Side Engine)
                </h2>
                <form onSubmit={handleMatch} className="flex flex-col sm:flex-row gap-3">
                  <select
                    value={matchAction}
                    onChange={(e) => setMatchAction(e.target.value)}
                    className="border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  >
                    {ACTION_OPTIONS.map((a) => (
                      <option key={a} value={a}>{a}</option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={matchResource}
                    onChange={(e) => setMatchResource(e.target.value)}
                    placeholder="Resource path (optional, e.g. .github/workflows/ci.yml)"
                    className="flex-1 border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
                  />
                  <Button type="submit" size="md" disabled={busy}>
                    <Play className="h-3.5 w-3.5" />
                    Evaluate
                  </Button>
                </form>

                {matchResult && (
                  <div className="flex flex-wrap items-center gap-3 border border-white/12 bg-[#00171a] p-4">
                    {matchResult.outcome === 'permitted' && (
                      <CheckCircle2 className="h-5 w-5 text-[#7be0d3] shrink-0" />
                    )}
                    {matchResult.outcome === 'denied' && (
                      <XCircle className="h-5 w-5 text-[#f3a6a6] shrink-0" />
                    )}
                    {matchResult.outcome === 'approval_required' && (
                      <AlertTriangle className="h-5 w-5 text-[#f3cf88] shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-bold uppercase tracking-wider text-white">
                        {matchResult.outcome.replace('_', ' ')}
                      </div>
                      <div className="text-xs text-white/70">{matchResult.reason}</div>
                    </div>
                    <Badge
                      variant={
                        matchResult.outcome === 'permitted'
                          ? 'verified'
                          : matchResult.outcome === 'denied'
                            ? 'blocked'
                            : 'review'
                      }
                    >
                      {matchResult.outcome}
                    </Badge>
                  </div>
                )}
              </Card>

              {/* Version History */}
              <Card className="space-y-3">
                <h2 className="text-sm font-semibold text-white">Version History</h2>
                <ul className="divide-y divide-white/[0.08]">
                  {versions.map((v) => (
                    <li key={v.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-3">
                        <span className="font-mono text-[#7ce3ec]">v{v.version_number}</span>
                        <Badge variant={statusBadgeVariant(v.status)}>{v.status}</Badge>
                        {v.is_immutable && (
                          <span className="font-mono text-[10px] uppercase text-white/45">
                            Immutable
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-[10.5px] text-white/40 truncate max-w-[200px]">
                        {v.content_sha256 ? `sha256:${v.content_sha256.slice(0, 12)}…` : 'unsigned'}
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
