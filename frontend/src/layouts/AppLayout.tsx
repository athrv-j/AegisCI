import { useState, type FormEvent } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import {
  LayoutDashboard,
  FileCode2,
  Bot,
  Shield,
  GitBranch,
  Activity,
  Box,
  Play,
  CheckSquare,
  SearchCode,
  GitPullRequest,
  Settings,
  Menu,
  X,
  ArrowLeft,
  LogOut,
  Plus,
} from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Badge } from '@/components/ui/Badge'
import { useAuth } from '@/context/AuthContext'
import { ApiError } from '@/lib/api'
import { AEGIS_EASE } from '@/lib/motion'
import { cn } from '@/lib/utils'

const NAV_ITEMS = [
  { to: '/app', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/app/contracts', label: 'Contract Studio', icon: FileCode2 },
  { to: '/app/agent-lab', label: 'AI Agent Lab', icon: Bot },
  { to: '/app/policies', label: 'Policy Engine', icon: Shield },
  { to: '/app/provenance', label: 'Provenance Tracker', icon: GitBranch },
  { to: '/app/drift', label: 'Intent Drift Timeline', icon: Activity },
  { to: '/app/digital-twin', label: 'Security Digital Twin', icon: Box },
  { to: '/app/executions', label: 'Execution Gateway', icon: Play },
  { to: '/app/approvals', label: 'Approval Center', icon: CheckSquare },
  { to: '/app/audit', label: 'Audit Explorer', icon: SearchCode },
  { to: '/app/github', label: 'GitHub Integration', icon: GitPullRequest },
  { to: '/app/settings', label: 'Settings', icon: Settings },
]

export function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [showCreateWs, setShowCreateWs] = useState(false)
  const [newWsName, setNewWsName] = useState('')
  const [wsError, setWsError] = useState('')
  const [creatingWs, setCreatingWs] = useState(false)
  const { user, workspaces, activeWorkspace, selectWorkspace, createWorkspace, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const prefersReducedMotion = Boolean(useReducedMotion())

  const currentNav =
    NAV_ITEMS.find((item) =>
      item.end ? location.pathname === item.to : location.pathname.startsWith(item.to)
    ) ?? NAV_ITEMS[0]

  const handleLogout = async () => {
    await logout()
    navigate('/login', { replace: true })
  }

  const handleCreateWorkspace = async (e: FormEvent) => {
    e.preventDefault()
    setWsError('')
    if (newWsName.trim().length < 2) {
      setWsError('Enter at least 2 characters.')
      return
    }
    setCreatingWs(true)
    try {
      await createWorkspace(newWsName.trim())
      setNewWsName('')
      setShowCreateWs(false)
    } catch (err) {
      setWsError(err instanceof ApiError ? err.message : 'Unable to create workspace.')
    } finally {
      setCreatingWs(false)
    }
  }

  return (
    <div className="min-h-screen w-full oqo-console-bg text-slate-100 flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:bg-[#2f94a0] focus:px-3 focus:py-1.5 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      <AnimatePresence>
        {sidebarOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="fixed inset-0 z-40 bg-black/65 backdrop-blur-sm lg:hidden"
            onClick={() => setSidebarOpen(false)}
          />
        )}
      </AnimatePresence>

      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 w-64 border-r border-white/[0.08] bg-[#001e22]/96 backdrop-blur-xl flex flex-col transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] lg:static lg:translate-x-0 shadow-[4px_0_32px_rgba(0,0,0,0.28)]',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        )}
      >
        <div className="flex h-16 items-center justify-between px-5 border-b border-white/[0.08]">
          <Link to="/" onClick={() => setSidebarOpen(false)} className="hover:opacity-90 transition-opacity">
            <AegisLogo tone="dark" />
          </Link>
          <button
            className="lg:hidden text-white/60 hover:text-white transition-colors"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Workspace Selector */}
        <div className="px-4 py-3.5 border-b border-white/[0.08] space-y-2">
          <div className="flex items-center justify-between">
            <label
              htmlFor="workspace-selector"
              className="text-[10px] font-mono uppercase tracking-[0.16em] text-white/45"
            >
              Workspace
            </label>
            <button
              type="button"
              onClick={() => {
                setShowCreateWs((v) => !v)
                setWsError('')
              }}
              aria-label="Create workspace"
              className="inline-flex items-center gap-1 text-[10px] font-mono uppercase text-[#7ce3ec] hover:text-white transition-colors cursor-pointer"
            >
              <Plus className={cn('h-3 w-3 transition-transform duration-200', showCreateWs && 'rotate-45')} />
              New
            </button>
          </div>
          <select
            id="workspace-selector"
            value={activeWorkspace?.id ?? ''}
            onChange={(e) => selectWorkspace(e.target.value)}
            className="w-full border border-white/12 bg-[#00171a]/90 px-2.5 py-1.5 text-xs text-white transition-colors hover:border-white/25 focus:border-[#68cad4] focus:outline-none"
          >
            {workspaces.map((ws) => (
              <option key={ws.id} value={ws.id}>
                {ws.name} ({ws.role.toUpperCase()})
              </option>
            ))}
          </select>

          <AnimatePresence initial={false}>
            {showCreateWs && (
              <motion.form
                initial={prefersReducedMotion ? { opacity: 1 } : { opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
                transition={{ duration: 0.22, ease: AEGIS_EASE }}
                onSubmit={handleCreateWorkspace}
                className="space-y-2 pt-1 overflow-hidden"
              >
                <input
                  type="text"
                  value={newWsName}
                  onChange={(e) => setNewWsName(e.target.value)}
                  placeholder="New workspace name"
                  className="w-full border border-white/15 bg-[#00171a] px-2.5 py-1.5 text-xs text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
                />
                {wsError && <p className="text-[10px] text-[#f3a6a6]">{wsError}</p>}
                <button
                  type="submit"
                  disabled={creatingWs}
                  className="w-full bg-[#2f94a0] py-1.5 text-[10px] font-bold uppercase tracking-[0.12em] text-white hover:bg-[#3ca8b5] transition-colors disabled:opacity-50 cursor-pointer"
                >
                  {creatingWs ? 'Creating…' : 'Create Workspace'}
                </button>
              </motion.form>
            )}
          </AnimatePresence>
        </div>

        <nav aria-label="Console navigation" className="flex-1 overflow-y-auto px-3 py-4 space-y-0.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = item.end
              ? location.pathname === item.to
              : location.pathname.startsWith(item.to)
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setSidebarOpen(false)}
                className={cn(
                  'relative flex items-center gap-3 px-3 py-2 text-[13px] font-medium transition-colors duration-200 group',
                  active ? 'text-[#a3e9f0]' : 'text-white/58 hover:text-white'
                )}
              >
                {active && (
                  <motion.span
                    layoutId="console-active-nav"
                    transition={
                      prefersReducedMotion
                        ? { duration: 0 }
                        : { type: 'spring', stiffness: 420, damping: 36 }
                    }
                    aria-hidden="true"
                    className="absolute inset-0 bg-[#2f94a0]/[0.16] border border-[#68cad4]/30"
                  >
                    <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] bg-[#68cad4]" />
                  </motion.span>
                )}
                <Icon
                  className={cn(
                    'relative z-10 h-4 w-4 shrink-0 transition-transform duration-200',
                    active ? 'text-[#68cad4]' : 'group-hover:translate-x-0.5'
                  )}
                />
                <span className="relative z-10 truncate">{item.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="border-t border-white/[0.08] p-4 space-y-3 bg-[#00171a]/45">
          {user && (
            <div className="space-y-0.5 px-1">
              <div className="text-xs font-semibold text-white truncate">{user.full_name}</div>
              <div className="text-[10.5px] font-mono text-white/45 truncate">{user.email}</div>
            </div>
          )}
          <div className="flex items-center justify-center gap-2 border border-[#55b0ba]/25 bg-[#0f7d72]/12 px-2.5 py-1.5">
            <span className="h-1.5 w-1.5 rounded-full bg-[#68cad4] oqo-live-dot" aria-hidden="true" />
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#87cad1]">
              Live Neon Workspace
            </span>
          </div>
          <div className="flex items-center justify-between px-1 pt-0.5">
            <Link
              to="/"
              className="flex items-center gap-1.5 text-xs text-white/55 hover:text-white transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Site
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="flex items-center gap-1.5 text-xs text-[#f3a6a6]/90 hover:text-white transition-colors cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-white/[0.08] bg-[#00171a]/75 backdrop-blur-xl px-5 sm:px-7">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden text-white/60 hover:text-white transition-colors"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 min-w-0 font-mono text-[10.5px] uppercase tracking-[0.16em]">
              <span className="hidden sm:inline text-white/40 truncate max-w-[180px]">
                {activeWorkspace ? activeWorkspace.name : 'Console'}
              </span>
              <span className="hidden sm:inline text-white/25">/</span>
              <span className="text-[#87cad1] truncate">{currentNav.label}</span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="hidden md:flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-[0.14em] text-white/45">
              <span className="h-1.5 w-1.5 rounded-full bg-[#68cad4] oqo-live-dot" aria-hidden="true" />
              RLS Enforced
            </div>
            {activeWorkspace && (
              <Badge variant="neutral" className="hidden sm:inline-flex">
                {activeWorkspace.role}
              </Badge>
            )}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="flex-1 p-5 sm:p-7 max-w-7xl w-full mx-auto focus:outline-none">
          <motion.div
            key={location.pathname}
            initial={prefersReducedMotion ? false : { opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.28, ease: AEGIS_EASE }}
          >
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  )
}
