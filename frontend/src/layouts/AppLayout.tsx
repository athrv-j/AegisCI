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
  Gauge,
  LogOut,
  Plus,
} from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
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
  { to: '/app/benchmarks', label: 'Benchmarks', icon: Gauge },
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
    <div className="aegis-ivory-console min-h-screen w-full flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:rounded-md focus:bg-[#a57d2c] focus:px-3 focus:py-1.5 focus:text-xs focus:font-medium focus:text-white"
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
            className="fixed inset-0 z-40 bg-[#181611]/35 backdrop-blur-sm lg:hidden"
            onClick={() => setSidebarOpen(false)}
          />
        )}
      </AnimatePresence>

      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 w-[252px] border-r border-[#b89244]/20 bg-[#fcfaf6]/96 backdrop-blur-xl flex flex-col transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] lg:static lg:translate-x-0 shadow-[2px_0_24px_rgba(140,108,42,0.05)]',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        )}
      >
        <div className="flex h-14 items-center justify-between px-4 border-b border-[#b89244]/16">
          <Link to="/" onClick={() => setSidebarOpen(false)} className="hover:opacity-85 transition-opacity">
            <AegisLogo tone="light" />
          </Link>
          <button
            className="lg:hidden text-[#6d6455] hover:text-[#181611] transition-colors"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Workspace Selector */}
        <div className="px-3 py-3 border-b border-[#b89244]/16 space-y-2">
          <div className="flex items-center justify-between px-1">
            <label
              htmlFor="workspace-selector"
              className="text-[11px] font-medium text-[#756c5c]"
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
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-[#8f6a1e] hover:bg-[#b89244]/10 hover:text-[#6e5014] transition-colors cursor-pointer"
            >
              <Plus className={cn('h-3 w-3 transition-transform duration-200', showCreateWs && 'rotate-45')} />
              New
            </button>
          </div>
          <select
            id="workspace-selector"
            value={activeWorkspace?.id ?? ''}
            onChange={(e) => selectWorkspace(e.target.value)}
            className="w-full rounded-lg border border-[#b89244]/25 bg-white px-2.5 py-1.5 text-[12.5px] font-medium text-[#181611] transition-colors hover:border-[#b89244]/45 focus:outline-none"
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
                  className="w-full rounded-lg border border-[#b89244]/28 bg-white px-2.5 py-1.5 text-xs text-[#181611] placeholder:text-[#8f8778] focus:outline-none"
                />
                {wsError && <p className="text-[11px] text-[#962b2b] px-1">{wsError}</p>}
                <button
                  type="submit"
                  disabled={creatingWs}
                  className="w-full rounded-lg bg-[#b08834] py-1.5 text-xs font-medium text-white hover:bg-[#997428] transition-colors disabled:opacity-50 cursor-pointer"
                >
                  {creatingWs ? 'Creating…' : 'Create workspace'}
                </button>
              </motion.form>
            )}
          </AnimatePresence>
        </div>

        <nav aria-label="Console navigation" className="flex-1 overflow-y-auto px-2.5 py-3 space-y-0.5">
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
                  'relative flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 group',
                  active ? 'text-[#181611]' : 'text-[#625a4c] hover:text-[#181611]'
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
                    className="absolute inset-0 rounded-lg bg-gradient-to-r from-[#d8b96d]/22 via-[#c9a456]/12 to-transparent border border-[#b89244]/32 shadow-[inset_0_1px_0_rgba(255,252,242,0.85)]"
                  >
                    <span className="absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-full bg-[#b08834]" />
                  </motion.span>
                )}
                <Icon
                  className={cn(
                    'relative z-10 h-[15px] w-[15px] shrink-0 transition-colors duration-150',
                    active ? 'text-[#9e7626]' : 'text-[#877d6b] group-hover:text-[#5c5344]'
                  )}
                />
                <span className="relative z-10 truncate">{item.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="border-t border-[#b89244]/16 p-3 space-y-2.5 bg-[#f7f3ea]/60">
          {user && (
            <div className="flex items-center gap-2.5 px-1.5">
              <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#dfc27e] to-[#b08834] text-[11px] font-semibold text-white shadow-[0_1px_3px_rgba(140,108,42,0.28)]">
                {user.full_name.slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="text-[12.5px] font-medium text-[#181611] truncate">{user.full_name}</div>
                <div className="text-[11px] text-[#756c5c] truncate">{user.email}</div>
              </div>
            </div>
          )}
          <div className="flex items-center justify-between px-1.5 pt-1 border-t border-[#b89244]/12">
            <Link
              to="/"
              className="flex items-center gap-1.5 text-[12px] text-[#6d6455] hover:text-[#181611] transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to site
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="flex items-center gap-1.5 text-[12px] text-[#6d6455] hover:text-[#962b2b] transition-colors cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-[#b89244]/16 bg-[#faf8f4]/84 backdrop-blur-xl px-5 sm:px-8">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              className="lg:hidden text-[#6d6455] hover:text-[#181611] transition-colors"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 min-w-0 text-[13px]">
              <span className="hidden sm:inline text-[#7c7363] truncate max-w-[180px]">
                {activeWorkspace ? activeWorkspace.name : 'Workspace'}
              </span>
              <span className="hidden sm:inline text-[#c2b28f]">/</span>
              <span className="font-semibold text-[#181611] truncate">{currentNav.label}</span>
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            {activeWorkspace && (
              <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[#b89244]/30 bg-white px-2.5 py-0.5 text-[11px] font-medium capitalize text-[#7d5e1c]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#b89244]" aria-hidden="true" />
                {activeWorkspace.role}
              </span>
            )}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="flex-1 px-5 py-7 sm:px-8 sm:py-8 max-w-[1320px] w-full mx-auto focus:outline-none">
          <motion.div
            key={location.pathname}
            initial={prefersReducedMotion ? false : { opacity: 0, y: 7 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, ease: AEGIS_EASE }}
          >
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  )
}
