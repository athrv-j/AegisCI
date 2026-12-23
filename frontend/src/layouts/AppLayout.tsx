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
    <div className="aegis-studio-light min-h-screen w-full oqo-console-bg text-[#0b0f12] flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:rounded-lg focus:bg-[#002125] focus:px-3 focus:py-1.5 focus:text-xs focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>

      <AnimatePresence>
        {sidebarOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="fixed inset-0 z-40 bg-[#050707]/35 backdrop-blur-[2px] lg:hidden"
            onClick={() => setSidebarOpen(false)}
          />
        )}
      </AnimatePresence>

      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 w-[256px] border-r border-[#0a0d0e]/[0.08] bg-[#eceef0] flex flex-col transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] lg:static lg:translate-x-0',
          sidebarOpen ? 'translate-x-0 shadow-2xl' : '-translate-x-full'
        )}
      >
        <div className="flex h-16 items-center justify-between px-5 border-b border-[#0a0d0e]/[0.07]">
          <Link to="/" onClick={() => setSidebarOpen(false)} className="hover:opacity-80 transition-opacity">
            <AegisLogo tone="light" />
          </Link>
          <button
            className="lg:hidden text-[#556068] hover:text-[#0b0f12] transition-colors"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Workspace Selector */}
        <div className="px-4 py-3.5 border-b border-[#0a0d0e]/[0.07] space-y-2">
          <div className="flex items-center justify-between px-0.5">
            <label
              htmlFor="workspace-selector"
              className="text-[11px] font-semibold text-[#647078]"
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
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#0e6b78] hover:bg-[#0a0d0e]/[0.05] transition-colors cursor-pointer"
            >
              <Plus className={cn('h-3 w-3 transition-transform duration-200', showCreateWs && 'rotate-45')} />
              New
            </button>
          </div>
          <select
            id="workspace-selector"
            value={activeWorkspace?.id ?? ''}
            onChange={(e) => selectWorkspace(e.target.value)}
            className="w-full rounded-[10px] border border-[#0a0d0e]/[0.12] bg-white px-2.5 py-2 text-[12.5px] font-medium text-[#0b0f12] shadow-[0_1px_2px_rgba(10,13,14,0.03)] focus:outline-none"
          >
            {workspaces.map((ws) => (
              <option key={ws.id} value={ws.id}>
                {ws.name} · {ws.role}
              </option>
            ))}
          </select>

          <AnimatePresence initial={false}>
            {showCreateWs && (
              <motion.form
                initial={prefersReducedMotion ? { opacity: 1 } : { opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
                transition={{ duration: 0.2, ease: AEGIS_EASE }}
                onSubmit={handleCreateWorkspace}
                className="space-y-2 pt-1 overflow-hidden"
              >
                <input
                  type="text"
                  value={newWsName}
                  onChange={(e) => setNewWsName(e.target.value)}
                  placeholder="Workspace name"
                  className="w-full rounded-[10px] border border-[#0a0d0e]/[0.12] bg-white px-2.5 py-1.5 text-xs focus:outline-none"
                />
                {wsError && <p className="text-[11px] text-[#b42318] px-1">{wsError}</p>}
                <button
                  type="submit"
                  disabled={creatingWs}
                  className="aegis-dark-pill w-full rounded-[10px] bg-[#002125] py-1.5 text-xs font-medium text-white hover:bg-[#0a363c] transition-colors disabled:opacity-50 cursor-pointer"
                >
                  {creatingWs ? 'Creating…' : 'Create workspace'}
                </button>
              </motion.form>
            )}
          </AnimatePresence>
        </div>

        <nav aria-label="Console navigation" className="flex-1 overflow-y-auto px-3 py-3 space-y-0.5">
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
                  'relative flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] font-medium transition-colors duration-150 group',
                  active ? 'aegis-dark-pill text-white' : 'text-[#48535a] hover:text-[#0b0f12] hover:bg-[#0a0d0e]/[0.045]'
                )}
              >
                {active && (
                  <motion.span
                    layoutId="console-active-nav"
                    transition={
                      prefersReducedMotion
                        ? { duration: 0 }
                        : { type: 'spring', stiffness: 460, damping: 38 }
                    }
                    aria-hidden="true"
                    className="absolute inset-0 rounded-[10px] bg-[#002125] shadow-[0_2px_8px_-2px_rgba(0,33,37,0.35)]"
                  />
                )}
                <Icon
                  className={cn(
                    'relative z-10 h-[15px] w-[15px] shrink-0 transition-colors duration-150',
                    active ? 'text-[#68cad4]' : 'text-[#738088] group-hover:text-[#0b0f12]'
                  )}
                />
                <span className="relative z-10 truncate">{item.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="border-t border-[#0a0d0e]/[0.07] p-3.5 space-y-2.5">
          {user && (
            <div className="flex items-center gap-2.5 px-1">
              <div className="aegis-dark-pill flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#002125] text-[12px] font-semibold text-white">
                {user.full_name.slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="text-[12.5px] font-semibold text-[#0b0f12] truncate">{user.full_name}</div>
                <div className="text-[11px] text-[#647078] truncate">{user.email}</div>
              </div>
            </div>
          )}
          <div className="flex items-center justify-between px-1 pt-2 border-t border-[#0a0d0e]/[0.06]">
            <Link
              to="/"
              className="flex items-center gap-1.5 text-[12px] font-medium text-[#556068] hover:text-[#0b0f12] transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Home
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="flex items-center gap-1.5 text-[12px] font-medium text-[#b42318]/85 hover:text-[#b42318] transition-colors cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-[#0a0d0e]/[0.07] bg-[#f3f4f6]/88 backdrop-blur-md px-5 sm:px-8">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              className="lg:hidden text-[#48535a] hover:text-[#0b0f12] transition-colors"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 min-w-0 text-[13px]">
              <span className="hidden sm:inline text-[#738088] truncate max-w-[190px]">
                {activeWorkspace ? activeWorkspace.name : 'Workspace'}
              </span>
              <span className="hidden sm:inline text-[#0a0d0e]/20">/</span>
              <span className="font-semibold text-[#0b0f12] truncate">{currentNav.label}</span>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            {activeWorkspace && (
              <Badge variant="neutral" className="hidden sm:inline-flex">
                {activeWorkspace.role}
              </Badge>
            )}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="flex-1 px-5 py-7 sm:px-9 sm:py-8 max-w-[1280px] w-full mx-auto focus:outline-none">
          <motion.div
            key={location.pathname}
            initial={prefersReducedMotion ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.24, ease: AEGIS_EASE }}
          >
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  )
}
