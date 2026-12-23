import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  CheckCircle2,
  Database,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { useAuth } from '@/context/AuthContext'
import { API_BASE, apiRequest, ApiError } from '@/lib/api'

interface WorkspaceMember {
  id: string
  user_id: string
  email: string
  full_name: string
  role: string
  is_active: boolean
  created_at: string
}

interface HealthCheck {
  status: string
  service?: string
  database?: string
  detail?: string
}

export function SettingsPage() {
  const { user, activeWorkspace, accessToken } = useAuth()
  const [members, setMembers] = useState<WorkspaceMember[]>([])
  const [apiHealth, setApiHealth] = useState<HealthCheck | null>(null)
  const [dbHealth, setDbHealth] = useState<HealthCheck | null>(null)

  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState<'admin' | 'developer' | 'reviewer' | 'viewer'>('viewer')

  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const canManageMembers =
    activeWorkspace?.role === 'owner' || activeWorkspace?.role === 'admin'

  const loadSettingsData = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const memData = await apiRequest<WorkspaceMember[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/members`,
        { accessToken, workspaceId: activeWorkspace.id }
      )
      setMembers(memData)

      // Direct health endpoint checks using configured API_BASE (non-envelope JSON)
      const [hRes, dRes] = await Promise.all([
        fetch(`${API_BASE}/api/health`).then((r) => r.json()).catch(() => ({ status: 'unreachable' })),
        fetch(`${API_BASE}/api/health/database`).then((r) => r.json()).catch(() => ({ status: 'unreachable' })),
      ])
      setApiHealth((hRes?.data ?? hRes) as HealthCheck)
      setDbHealth((dRes?.data ?? dRes) as HealthCheck)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load workspace settings.')
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken])

  useEffect(() => {
    void loadSettingsData()
  }, [loadSettingsData])

  const handleAddMember = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeWorkspace || !accessToken || !canManageMembers) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const created = await apiRequest<WorkspaceMember>(
        `/api/v1/workspaces/${activeWorkspace.id}/members`,
        {
          accessToken,
          workspaceId: activeWorkspace.id,
          method: 'POST',
          body: JSON.stringify({ email: inviteEmail.trim(), role: inviteRole }),
        }
      )
      setInviteEmail('')
      setNotice(`Added ${created.email} as ${created.role.toUpperCase()}.`)
      await loadSettingsData()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to add workspace member.')
    } finally {
      setBusy(false)
    }
  }

  const handleRemoveMember = async (member: WorkspaceMember) => {
    if (!activeWorkspace || !accessToken || !canManageMembers) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await apiRequest<{ removed: boolean }>(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${member.id}`,
        { accessToken, workspaceId: activeWorkspace.id, method: 'DELETE' }
      )
      setNotice(`Removed ${member.email} from workspace.`)
      await loadSettingsData()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to remove workspace member.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Workspace Settings</h1>
          <p className="text-sm text-white/60 mt-1">
            Authenticated profile, workspace members &amp; RBAC, live Neon health checks, and
            honest capability status.
          </p>
        </div>
        <Button size="sm" variant="secondary" onClick={loadSettingsData} disabled={loading}>
          {loading ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          Refresh
        </Button>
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

      {/* Profile, Workspace, Health */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="space-y-1.5">
          <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
            Authenticated User
          </div>
          <div className="text-sm font-semibold text-white">{user?.full_name ?? '—'}</div>
          <div className="font-mono text-xs text-white/60 break-all">{user?.email ?? '—'}</div>
          <div className="font-mono text-[10px] text-white/40 pt-1">
            Session refreshes silently every 12 minutes via HttpOnly cookie.
          </div>
        </Card>

        <Card className="space-y-1.5">
          <div className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
            Active Workspace
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-white">{activeWorkspace?.name ?? '—'}</span>
            {activeWorkspace && <Badge variant="neutral">{activeWorkspace.role}</Badge>}
          </div>
          <div className="font-mono text-xs text-white/60 truncate">
            id: {activeWorkspace?.id ?? '—'}
          </div>
          <div className="font-mono text-[10px] text-white/40 pt-1">
            UI role labels are previews only; all authorization is enforced server-side.
          </div>
        </Card>

        <Card className="space-y-2">
          <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#68cad4]">
            <Database className="h-3.5 w-3.5" />
            Live Health Checks
          </div>
          <div className="flex items-center justify-between text-xs">
            <span className="text-white/70">FastAPI Server</span>
            <Badge variant={apiHealth?.status === 'healthy' || apiHealth?.status === 'ok' ? 'verified' : 'review'}>
              {apiHealth?.status ?? 'checking…'}
            </Badge>
          </div>
          <div className="flex items-center justify-between text-xs">
            <span className="text-white/70">Neon PostgreSQL</span>
            <Badge variant={dbHealth?.status === 'healthy' || dbHealth?.status === 'ok' ? 'verified' : 'blocked'}>
              {dbHealth?.status ?? 'checking…'}
            </Badge>
          </div>
        </Card>
      </div>

      {/* Members management */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-[#68cad4]" />
            <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
              Workspace Members ({members.length})
            </h2>
          </div>
          {!canManageMembers && (
            <Badge variant="neutral">Read-only (requires OWNER or ADMIN to manage)</Badge>
          )}
        </div>

        <form onSubmit={handleAddMember} className="grid grid-cols-1 sm:grid-cols-12 gap-3">
          <input
            type="email"
            required
            disabled={!canManageMembers || busy}
            value={inviteEmail}
            onChange={(e) => setInviteEmail(e.target.value)}
            placeholder="Existing AegisCI user email"
            className="sm:col-span-6 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white disabled:opacity-50 focus:border-[#68cad4] focus:outline-none"
          />
          <select
            disabled={!canManageMembers || busy}
            value={inviteRole}
            onChange={(e) =>
              setInviteRole(e.target.value as 'admin' | 'developer' | 'reviewer' | 'viewer')
            }
            className="sm:col-span-3 border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white disabled:opacity-50 focus:border-[#68cad4] focus:outline-none"
            aria-label="Member role"
          >
            <option value="viewer">viewer</option>
            <option value="developer">developer</option>
            <option value="reviewer">reviewer</option>
            <option value="admin">admin</option>
          </select>
          <div className="sm:col-span-3">
            <Button
              type="submit"
              size="sm"
              className="w-full"
              disabled={!canManageMembers || busy || !inviteEmail.trim()}
              title={
                canManageMembers
                  ? 'Add existing registered user to workspace'
                  : 'Only OWNER or ADMIN can add workspace members'
              }
            >
              <UserPlus className="h-3.5 w-3.5" />
              Add Member
            </Button>
          </div>
        </form>

        <div className="divide-y divide-white/10">
          {members.map((m) => (
            <div key={m.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium text-white">{m.full_name}</span>
                  <Badge variant="neutral">{m.role}</Badge>
                </div>
                <div className="font-mono text-[10px] text-white/50">{m.email}</div>
              </div>
              {canManageMembers && m.user_id !== user?.id && (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => void handleRemoveMember(m)}
                  aria-label={`Remove ${m.email}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Remove
                </Button>
              )}
            </div>
          ))}
        </div>
      </Card>

      {/* Honest unsupported / deferred features */}
      <Card className="space-y-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[#68cad4]" />
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-white">
            Intentionally Unimplemented / Hardening Pending
          </h2>
        </div>
        <ul className="list-disc pl-4 space-y-1 text-xs text-white/65">
          <li>Email / Slack approval notifications (in-app status only in Phase 16).</li>
          <li>Multi-signer quorum collection beyond single authorized reviewer resolution.</li>
          <li>External audit receipt anchoring (WORM object storage / transparency log).</li>
          <li>Production GitHub write executors (Phase 15 defaults to dry-run; live GitHub writes absent).</li>
          <li>Dedicated `NOBYPASSRLS` runtime PostgreSQL role (recommended before production launch).</li>
        </ul>
      </Card>
    </div>
  )
}
