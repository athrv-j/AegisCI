import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  GitPullRequest,
  Loader2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Unlink,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'

interface GitHubStatus {
  github_app_configured: boolean
  app_slug: string | null
  webhook_secret_configured: boolean
  encryption_key_configured: boolean
  install_url: string | null
  direct_execution_enabled: boolean
  untrusted_content_policy: string
}

interface GitHubInstallation {
  id: string
  installation_id: string
  account_id: string
  account_login: string
  account_type: string
  status: string
  permissions: Record<string, string>
  has_encrypted_token: boolean
  disconnected_at: string | null
  created_at: string
}

interface GitHubRepoConn {
  id: string
  installation_pk_id: string
  repository_id: string | null
  github_repo_id: string
  full_name: string
  default_branch: string
  is_private: boolean
  is_selected: boolean
  status: string
}

interface WebhookDelivery {
  id: string
  delivery_id: string
  installation_id: string | null
  repository_full_name: string | null
  event_type: string
  actor_login: string | null
  subject_ref: string | null
  payload_sha256: string
  content_excerpt: string | null
  signature_verified: boolean
  is_untrusted_input: boolean
  processing_status: string
  diagnostic_message: string | null
  created_at: string
}

interface Paginated<T> {
  items: T[]
  total: number
}

function statusVariant(s: string): 'verified' | 'blocked' | 'review' | 'neutral' {
  if (s === 'active' || s === 'processed' || s === 'connected') return 'verified'
  if (s === 'deleted' || s.startsWith('rejected') || s === 'failed') return 'blocked'
  if (s === 'ignored_unsupported' || s === 'suspended') return 'review'
  return 'neutral'
}

export function GitHubIntegrationPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [ghStatus, setGhStatus] = useState<GitHubStatus | null>(null)
  const [installations, setInstallations] = useState<GitHubInstallation[]>([])
  const [repos, setRepos] = useState<GitHubRepoConn[]>([])
  const [deliveries, setDeliveries] = useState<WebhookDelivery[]>([])
  const [statusFilter, setStatusFilter] = useState('')

  // Connect form
  const [showConnect, setShowConnect] = useState(false)
  const [showGuide, setShowGuide] = useState(true)
  const [instId, setInstId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [accountLogin, setAccountLogin] = useState('')
  const [accountType, setAccountType] = useState<'Organization' | 'User'>('Organization')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const ghBase = activeWorkspace ? `/api/v1/workspaces/${activeWorkspace.id}/github` : ''

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const opts = { accessToken, workspaceId: activeWorkspace.id }
    const delQuery = statusFilter
      ? `?page_size=30&processing_status=${encodeURIComponent(statusFilter)}`
      : '?page_size=30'
    try {
      const [stData, instData, repoData, delData] = await Promise.all([
        apiRequest<GitHubStatus>(`${ghBase}/status`, opts),
        apiRequest<GitHubInstallation[]>(`${ghBase}/installations`, opts),
        apiRequest<GitHubRepoConn[]>(`${ghBase}/repositories`, opts),
        apiRequest<Paginated<WebhookDelivery>>(`${ghBase}/deliveries${delQuery}`, opts),
      ])
      setGhStatus(stData)
      setInstallations(instData)
      setRepos(repoData)
      setDeliveries(delData.items)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load GitHub integration data.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken, ghBase, statusFilter])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleConnect = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await apiRequest<GitHubInstallation>(`${ghBase}/installations/connect`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
        body: JSON.stringify({
          installation_id: instId.trim(),
          account_id: accountId.trim(),
          account_login: accountLogin.trim(),
          account_type: accountType,
          permissions: { issues: 'read', pull_requests: 'read', metadata: 'read' },
        }),
      })
      setShowConnect(false)
      setInstId('')
      setAccountId('')
      setAccountLogin('')
      setNotice('GitHub App installation associated with this workspace.')
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to connect installation.')
    } finally {
      setBusy(false)
    }
  }

  const handleDiscover = async (instPkId: string) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const found = await apiRequest<GitHubRepoConn[]>(
        `${ghBase}/installations/${instPkId}/discover-repos`,
        { accessToken, workspaceId: activeWorkspace.id, method: 'POST' }
      )
      setNotice(`Discovered ${found.length} repository connection(s) from GitHub.`)
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Repository discovery failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleDisconnect = async (instPkId: string) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await apiRequest<GitHubInstallation>(`${ghBase}/installations/${instPkId}/disconnect`, {
        accessToken,
        workspaceId: activeWorkspace.id,
        method: 'POST',
      })
      setNotice('GitHub App installation disconnected and repository links removed.')
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to disconnect installation.')
    } finally {
      setBusy(false)
    }
  }

  const handleToggleRepo = async (repoConn: GitHubRepoConn) => {
    if (!activeWorkspace || !accessToken) return
    setError('')
    setNotice('')
    try {
      await apiRequest<GitHubRepoConn>(
        `${ghBase}/repositories/${repoConn.id}/toggle?selected=${!repoConn.is_selected}`,
        { accessToken, workspaceId: activeWorkspace.id, method: 'POST' }
      )
      setNotice(
        `${repoConn.full_name} ${!repoConn.is_selected ? 'connected' : 'disconnected'}.`
      )
      await loadAll()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to update repository connection.')
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">GitHub Integration</h1>
          <p className="text-sm text-white/60 mt-1">
            Least-privilege GitHub App installation, HMAC-SHA256 verified webhooks, delivery replay
            protection, and untrusted external content ingestion.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {ghStatus?.install_url && (
            <a
              href={ghStatus.install_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 border border-[#68cad4]/40 bg-[#0f7d72]/20 px-3 py-1.5 text-xs font-medium text-[#87cad1] hover:bg-[#0f7d72]/35"
            >
              Install GitHub App <ExternalLink className="h-3.5 w-3.5" />
            </a>
          )}
          <Button size="sm" variant="secondary" onClick={() => setShowGuide((v) => !v)}>
            <BookOpen className="h-3.5 w-3.5" />
            Setup Guide
            {showGuide ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </Button>
          <Button size="sm" variant="secondary" onClick={loadAll} disabled={loading}>
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowConnect((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            {showConnect ? 'Close' : 'Connect Installation'}
          </Button>
        </div>
      </div>

      {/* Untrusted input notice */}
      <div
        role="note"
        className="border border-[#e3a338]/35 bg-[#e3a338]/10 px-4 py-3 text-xs text-[#f6dfa8] flex items-start gap-3"
      >
        <ShieldAlert className="h-4 w-4 shrink-0 text-[#f1c46d] mt-0.5" />
        <div>
          <span className="font-mono uppercase tracking-[0.12em] font-semibold">
            External GitHub Content Is Untrusted — No Direct Execution
          </span>
          <p className="text-[#f6dfa8]/80 mt-0.5">
            Issue bodies, PR descriptions, comments, and review notes are strictly tagged as
            untrusted external input. They never represent developer-approved task intent and never
            directly execute privileged actions.
          </p>
        </div>
      </div>

      {/* Honest config status strip */}
      {ghStatus && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 font-mono text-[11px]">
          <div className="border border-white/10 bg-[#002125] px-3 py-2 flex items-center justify-between">
            <span className="text-white/55">GitHub App Creds</span>
            <Badge variant={ghStatus.github_app_configured ? 'verified' : 'review'}>
              {ghStatus.github_app_configured ? 'configured' : 'not set'}
            </Badge>
          </div>
          <div className="border border-white/10 bg-[#002125] px-3 py-2 flex items-center justify-between">
            <span className="text-white/55">Webhook Secret</span>
            <Badge variant={ghStatus.webhook_secret_configured ? 'verified' : 'review'}>
              {ghStatus.webhook_secret_configured ? 'configured' : 'not set'}
            </Badge>
          </div>
          <div className="border border-white/10 bg-[#002125] px-3 py-2 flex items-center justify-between">
            <span className="text-white/55">Token Encryption</span>
            <Badge variant={ghStatus.encryption_key_configured ? 'verified' : 'review'}>
              {ghStatus.encryption_key_configured ? 'configured' : 'not set'}
            </Badge>
          </div>
          <div className="border border-white/10 bg-[#002125] px-3 py-2 flex items-center justify-between">
            <span className="text-white/55">Direct Execution</span>
            <Badge variant="blocked">disabled</Badge>
          </div>
        </div>
      )}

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

      {/* User-friendly Step-by-Step Setup Guide */}
      {showGuide && (
        <Card className="space-y-4 border-[#68cad4]/25">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-[#68cad4]" />
              <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
                How to Connect Your GitHub Repository
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setShowGuide(false)}
              className="font-mono text-[10px] uppercase tracking-[0.14em] text-white/45 hover:text-white/80"
            >
              Hide
            </button>
          </div>

          <ol className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <li className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                Step 01 — Install App
              </div>
              <p className="text-white/75 leading-relaxed">
                Install the GitHub App on your account or org and choose which repositories AegisCI
                may read (least-privilege: <span className="font-mono text-white/90">Issues</span>,{' '}
                <span className="font-mono text-white/90">Pull requests</span>,{' '}
                <span className="font-mono text-white/90">Metadata</span>).
              </p>
              {ghStatus?.install_url ? (
                <a
                  href={ghStatus.install_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 pt-1 font-mono text-[11px] text-[#87cad1] hover:underline"
                >
                  Open install page <ExternalLink className="h-3 w-3" />
                </a>
              ) : (
                <p className="font-mono text-[10px] text-[#f1c46d] pt-1">
                  Admin: set GITHUB_APP_ID, GITHUB_APP_SLUG &amp; GITHUB_APP_PRIVATE_KEY in backend/.env.
                </p>
              )}
            </li>

            <li className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                Step 02 — Copy 3 IDs
              </div>
              <ul className="space-y-1 text-white/70">
                <li>
                  <span className="font-mono text-white/90">Installation ID</span>: number at the
                  end of{' '}
                  <span className="font-mono text-[10px] text-[#87cad1] break-all">
                    github.com/settings/installations/&lt;ID&gt;
                  </span>
                </li>
                <li>
                  <span className="font-mono text-white/90">Account ID</span>: numeric{' '}
                  <span className="font-mono text-[#87cad1]">&quot;id&quot;</span> from{' '}
                  <span className="font-mono text-[10px] text-[#87cad1] break-all">
                    api.github.com/users/&lt;username&gt;
                  </span>
                </li>
                <li>
                  <span className="font-mono text-white/90">Account Login</span>: your GitHub
                  username or org name.
                </li>
              </ul>
            </li>

            <li className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                Step 03 — Connect &amp; Discover
              </div>
              <p className="text-white/75 leading-relaxed">
                Click <span className="font-mono text-white/90">Connect Installation</span>, paste
                those 3 values, then click{' '}
                <span className="font-mono text-white/90">Discover Repos</span> to fetch your real
                repositories from GitHub.
              </p>
              <button
                type="button"
                onClick={() => setShowConnect(true)}
                className="pt-1 font-mono text-[11px] text-[#87cad1] hover:underline"
              >
                Open Connect form →
              </button>
            </li>

            <li className="border border-white/10 bg-[#00171a] p-3 space-y-1.5">
              <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
                Step 04 — Select &amp; Webhooks
              </div>
              <p className="text-white/75 leading-relaxed">
                Click <span className="font-mono text-white/90">Select</span> beside each repo so it
                appears in Contract Studio, Agent Lab, Digital Twin &amp; Intent Drift.
              </p>
              <p className="font-mono text-[10px] text-white/45 pt-1">
                Webhook URL: /api/v1/github/webhooks (use HTTPS or a tunnel in local dev).
              </p>
            </li>
          </ol>

          <p className="font-mono text-[10px] text-white/45 border-t border-white/10 pt-2.5">
            Note: Installing the App requires server credentials configured in{' '}
            <span className="text-white/70">backend/.env</span> (GITHUB_APP_ID, GITHUB_APP_SLUG,
            GITHUB_APP_PRIVATE_KEY, GITHUB_WEBHOOK_SECRET, CREDENTIALS_ENCRYPTION_KEY). Secrets are
            never displayed in this interface.
          </p>
        </Card>
      )}

      {showConnect && (
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Associate GitHub App Installation
          </h2>
          <form onSubmit={handleConnect} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <div className="space-y-1">
              <input
                required
                value={instId}
                onChange={(e) => setInstId(e.target.value)}
                placeholder="Installation ID (e.g. 58492011)"
                className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
              />
              <p className="font-mono text-[10px] text-white/40">
                From github.com/settings/installations/&lt;ID&gt;
              </p>
            </div>
            <div className="space-y-1">
              <input
                required
                value={accountId}
                onChange={(e) => setAccountId(e.target.value)}
                placeholder="Account / Org ID (numeric)"
                className="w-full border border-white/15 bg-[#00171a] px-3 py-2 font-mono text-xs text-white focus:border-[#68cad4] focus:outline-none"
              />
              <p className="font-mono text-[10px] text-white/40">
                {accountLogin.trim() ? (
                  <a
                    href={`https://api.github.com/users/${encodeURIComponent(accountLogin.trim())}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#87cad1] hover:underline"
                  >
                    Lookup &quot;id&quot; for {accountLogin.trim()} ↗
                  </a>
                ) : (
                  'Numeric "id" from api.github.com/users/<login>'
                )}
              </p>
            </div>
            <div className="space-y-1">
              <input
                required
                value={accountLogin}
                onChange={(e) => setAccountLogin(e.target.value)}
                placeholder="Account Login (e.g. my-org)"
                className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              />
              <p className="font-mono text-[10px] text-white/40">Your GitHub username or org</p>
            </div>
            <div className="space-y-1">
              <select
                value={accountType}
                onChange={(e) => setAccountType(e.target.value as 'Organization' | 'User')}
                className="w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none"
              >
                <option value="Organization">Organization</option>
                <option value="User">User</option>
              </select>
              <p className="font-mono text-[10px] text-white/40">Account owner type</p>
            </div>
            <div className="sm:col-span-4 flex justify-end">
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Associate Installation'}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* Installations */}
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Installations ({installations.length})
          </h2>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading installations…
            </div>
          ) : installations.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No GitHub App installations connected to this workspace yet.
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {installations.map((inst) => (
                <div key={inst.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-white">{inst.account_login}</span>
                      <Badge variant={statusVariant(inst.status)}>{inst.status}</Badge>
                    </div>
                    <div className="font-mono text-[10px] text-white/45">
                      install_id: {inst.installation_id} · {inst.account_type} · token_encrypted:{' '}
                      {String(inst.has_encrypted_token)}
                    </div>
                  </div>
                  {inst.status === 'active' && (
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy}
                        onClick={() => void handleDiscover(inst.id)}
                      >
                        Discover Repos
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy}
                        onClick={() => void handleDisconnect(inst.id)}
                      >
                        <Unlink className="h-3.5 w-3.5" />
                        Disconnect
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* Repository Connections */}
        <Card className="space-y-4">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Repositories ({repos.length})
          </h2>
          {loading ? (
            <div className="flex items-center gap-2 text-xs text-white/50 py-6">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading repositories…
            </div>
          ) : repos.length === 0 ? (
            <p className="text-xs text-white/50 py-4">
              No repositories discovered yet. Connect an installation and run Discover Repos (requires configured GitHub App credentials).
            </p>
          ) : (
            <div className="divide-y divide-white/10">
              {repos.map((r) => (
                <div key={r.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <GitPullRequest className="h-3.5 w-3.5 text-[#68cad4]" />
                      <span className="font-mono text-xs text-white">{r.full_name}</span>
                      <Badge variant={r.is_selected ? 'verified' : 'neutral'}>
                        {r.is_selected ? 'selected' : 'available'}
                      </Badge>
                    </div>
                    <div className="font-mono text-[10px] text-white/45">
                      branch: {r.default_branch} · {r.is_private ? 'private' : 'public'} · status:{' '}
                      {r.status}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void handleToggleRepo(r)}
                  >
                    {r.is_selected ? 'Disconnect' : 'Select'}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Verified Webhook Deliveries */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Verified Webhook Deliveries ({deliveries.length})
          </h2>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="border border-white/15 bg-[#00171a] px-2 py-1 text-[11px] text-white focus:border-[#68cad4] focus:outline-none"
            aria-label="Filter webhook deliveries by status"
          >
            <option value="">All statuses</option>
            <option value="processed">processed</option>
            <option value="ignored_unsupported">ignored_unsupported</option>
            <option value="rejected_disconnected">rejected_disconnected</option>
            <option value="rejected_repo_not_connected">rejected_repo_not_connected</option>
          </select>
        </div>
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-white/50 py-6">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading deliveries…
          </div>
        ) : deliveries.length === 0 ? (
          <p className="text-xs text-white/50 py-4">
            No verified webhook deliveries received for this workspace yet.
          </p>
        ) : (
          <div className="space-y-2">
            {deliveries.map((d) => (
              <div
                key={d.id}
                className="border border-white/10 bg-[#00171a] px-3 py-2.5 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-[#87cad1]">{d.event_type}</span>
                    <Badge variant={statusVariant(d.processing_status)}>
                      {d.processing_status}
                    </Badge>
                    {d.signature_verified && <Badge variant="verified">sig ok</Badge>}
                    {d.is_untrusted_input && (
                      <Badge variant="review">
                        <AlertTriangle className="h-3 w-3 mr-1 inline" />
                        untrusted input
                      </Badge>
                    )}
                  </div>
                  <span className="font-mono text-[10px] text-white/40">
                    {new Date(d.created_at).toLocaleString()}
                  </span>
                </div>
                <div className="font-mono text-[10px] text-white/50 flex flex-wrap gap-x-3">
                  <span>delivery: {d.delivery_id}</span>
                  {d.repository_full_name && <span>repo: {d.repository_full_name}</span>}
                  {d.actor_login && <span>actor: {d.actor_login}</span>}
                  {d.subject_ref && <span>ref: {d.subject_ref}</span>}
                </div>
                {d.diagnostic_message && (
                  <p className="text-[11px] text-white/65">{d.diagnostic_message}</p>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
