import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { animate, motion, useReducedMotion } from 'framer-motion'
import {
  ArrowUpRight,
  ShieldCheck,
  ShieldAlert,
  FileCheck2,
  Bot,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'
import { AEGIS_EASE, fadeUpVariants, staggerContainerVariants } from '@/lib/motion'

function AnimatedCount({ value }: { value: number }) {
  const prefersReducedMotion = Boolean(useReducedMotion())
  const [display, setDisplay] = useState(value)

  useEffect(() => {
    if (prefersReducedMotion) {
      setDisplay(value)
      return
    }
    const controls = animate(display, value, {
      duration: 0.65,
      ease: AEGIS_EASE,
      onUpdate: (latest) => setDisplay(Math.round(latest)),
    })
    return () => controls.stop()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, prefersReducedMotion])

  return <span className="tabular-nums">{display}</span>
}

interface OverviewSummaryPayload {
  counts: {
    agents: number
    repositories: number
    contracts: number
    decisions: number
    pendingApprovals: number
    simulations: number
    driftSignals: number
    executions: number
    auditReceipts: number
  }
  audit_intact: boolean
  proposals: ActionProposalItem[]
  decisions: DecisionItem[]
}

interface ActionProposalItem {
  id: string
  tool_name: string
  target_path: string | null
  summary: string
  status: 'pending' | 'verified' | 'blocked' | 'escalated' | 'executed'
  created_at: string
}

interface DecisionItem {
  id: string
  proposal_id: string
  verdict: 'allow' | 'deny' | 'escalate'
  drift_score: number
  reason: string
  created_at: string
}

export function OverviewPage() {
  const { activeWorkspace, accessToken } = useAuth()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [counts, setCounts] = useState({
    agents: 0,
    repositories: 0,
    contracts: 0,
    decisions: 0,
    pendingApprovals: 0,
    simulations: 0,
    driftSignals: 0,
    executions: 0,
    auditReceipts: 0,
  })
  const [auditIntact, setAuditIntact] = useState<boolean | null>(null)
  const [proposals, setProposals] = useState<ActionProposalItem[]>([])
  const [decisions, setDecisions] = useState<DecisionItem[]>([])

  const loadWorkspaceData = useCallback(async () => {
    if (!activeWorkspace || !accessToken) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    const base = `/api/v1/workspaces/${activeWorkspace.id}`
    const opts = { accessToken, workspaceId: activeWorkspace.id }

    try {
      const overview = await apiRequest<OverviewSummaryPayload>(`${base}/overview`, opts)
      setCounts(overview.counts)
      setAuditIntact(overview.audit_intact)
      setProposals(overview.proposals)
      setDecisions(overview.decisions)
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'Failed to load workspace records from Neon PostgreSQL.'
      )
    } finally {
      setLoading(false)
    }
  }, [activeWorkspace, accessToken])

  useEffect(() => {
    loadWorkspaceData()
  }, [loadWorkspaceData])

  const kpis = [
    { key: 'contracts', label: 'Intent Contracts', value: counts.contracts, icon: FileCheck2 },
    { key: 'agents', label: 'Registered Agents', value: counts.agents, icon: Bot },
    { key: 'repos', label: 'Connected Repositories', value: counts.repositories, icon: ShieldCheck },
    { key: 'decisions', label: 'Security Decisions', value: counts.decisions, icon: ShieldAlert },
  ]

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Overview Dashboard</h1>
          <p className="text-sm text-white/60 mt-1">
            Live Neon PostgreSQL records for{' '}
            <span className="text-white font-medium">
              {activeWorkspace?.name ?? 'current workspace'}
            </span>
            .
          </p>
        </div>
        <Button size="sm" variant="secondary" onClick={loadWorkspaceData} disabled={loading}>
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

      {/* KPI Grid */}
      <motion.div
        variants={staggerContainerVariants}
        initial="hidden"
        animate="visible"
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
      >
        {kpis.map((kpi, idx) => {
          const Icon = kpi.icon
          return (
            <motion.div
              key={kpi.key}
              variants={fadeUpVariants}
              className="group relative oqo-card-surface border border-white/[0.09] p-5 transition-[border-color,transform] duration-250 hover:-translate-y-0.5 hover:border-[#68cad4]/40 overflow-hidden"
            >
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-0 top-0 h-[1.5px] bg-gradient-to-r from-[#68cad4]/0 via-[#68cad4]/65 to-[#68cad4]/0 opacity-0 group-hover:opacity-100 transition-opacity duration-300"
              />
              <div className="flex items-center justify-between text-white/50 mb-4">
                <span className="font-mono text-[10px] uppercase tracking-[0.14em]">
                  0{idx + 1} — {kpi.label}
                </span>
                <Icon className="h-4 w-4 text-[#68cad4]/85 shrink-0 transition-transform duration-200 group-hover:scale-110" />
              </div>
              <div className="text-3xl font-bold text-white tracking-[-0.03em]">
                {loading ? <span className="text-white/30">—</span> : <AnimatedCount value={kpi.value} />}
              </div>
              <div className="text-[10px] font-mono text-white/38 mt-2 uppercase tracking-[0.12em]">
                Live Neon count
              </div>
            </motion.div>
          )
        })}
      </motion.div>

      {/* Pipeline Stage Status Strip (strictly separate stages) */}
      <motion.div
        variants={staggerContainerVariants}
        initial="hidden"
        animate="visible"
        className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3"
      >
        {[
          { label: 'Drift Signals', value: counts.driftSignals, to: '/app/drift' },
          { label: 'Twin Simulations', value: counts.simulations, to: '/app/digital-twin' },
          { label: 'Pending Approvals', value: counts.pendingApprovals, to: '/app/approvals' },
          { label: 'Execution Attempts', value: counts.executions, to: '/app/executions' },
          {
            label: 'Audit Receipts',
            value: counts.auditReceipts,
            to: '/app/audit',
            statusLabel: auditIntact === null ? undefined : auditIntact ? 'INTACT' : 'ISSUE',
          },
        ].map((stage) => (
          <motion.div key={stage.label} variants={fadeUpVariants}>
            <Link
              to={stage.to}
              className="group flex flex-col justify-between h-full border border-white/[0.08] bg-[#001417]/80 px-4 py-3.5 transition-[border-color,background-color,transform] duration-200 hover:-translate-y-0.5 hover:border-[#68cad4]/45 hover:bg-[#002125]/90"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-white/48">
                  {stage.label}
                </span>
                <ArrowUpRight className="h-3.5 w-3.5 text-white/25 group-hover:text-[#68cad4] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all" />
              </div>
              <div className="flex items-baseline gap-2 mt-1.5">
                <span className="text-xl font-bold text-white tracking-tight">
                  {loading ? '—' : <AnimatedCount value={stage.value} />}
                </span>
                {!loading && stage.statusLabel && (
                  <span
                    className={`font-mono text-[9.5px] uppercase tracking-[0.14em] ${
                      auditIntact ? 'text-[#7ce3ec]' : 'text-[#f3a6a6]'
                    }`}
                  >
                    {stage.statusLabel}
                  </span>
                )}
              </div>
            </Link>
          </motion.div>
        ))}
      </motion.div>

      {/* Recent Action Proposals */}
      <div className="oqo-card-surface border border-white/[0.09] overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-4 px-5 sm:px-6 py-4 border-b border-white/10">
          <h2 className="text-base font-semibold text-white">Action Proposals</h2>
          <Link
            to="/app/contracts"
            className="text-xs font-semibold uppercase tracking-[0.1em] text-[#7ce3ec] hover:text-white transition-colors"
          >
            Open Contract Studio →
          </Link>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm min-w-[600px]">
            <thead className="bg-[#00171a]/70 text-[10px] font-mono uppercase tracking-[0.14em] text-white/50 border-b border-white/10">
              <tr>
                <th className="px-6 py-3 font-semibold">Tool</th>
                <th className="px-6 py-3 font-semibold">Summary</th>
                <th className="px-6 py-3 font-semibold">Target</th>
                <th className="px-6 py-3 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.07]">
              {loading ? (
                <tr>
                  <td colSpan={4} className="px-6 py-10 text-center text-xs font-mono text-white/50">
                    Loading workspace records…
                  </td>
                </tr>
              ) : proposals.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-6 py-10 text-center text-xs font-mono text-white/50">
                    No action proposals recorded in this workspace yet.
                  </td>
                </tr>
              ) : (
                proposals.map((p) => (
                  <tr key={p.id} className="hover:bg-white/[0.03] transition-colors">
                    <td className="px-6 py-4 font-mono text-xs text-[#7ce3ec]">{p.tool_name}</td>
                    <td className="px-6 py-4 text-white/90">{p.summary}</td>
                    <td className="px-6 py-4 font-mono text-xs text-white/60">
                      {p.target_path || '—'}
                    </td>
                    <td className="px-6 py-4">
                      <Badge
                        variant={
                          p.status === 'verified' || p.status === 'executed'
                            ? 'verified'
                            : p.status === 'blocked'
                              ? 'blocked'
                              : 'review'
                        }
                      >
                        {p.status}
                      </Badge>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Recent Security Decisions (Read-only) */}
      <div className="oqo-card-surface border border-white/[0.09] overflow-hidden">
        <div className="px-5 sm:px-6 py-4 border-b border-white/[0.08]">
          <h2 className="text-base font-semibold text-white">Security Decisions (Read-Only)</h2>
        </div>
        <div className="p-5 sm:p-6">
          {decisions.length === 0 ? (
            <p className="text-xs font-mono text-white/50 text-center py-6">
              No security decisions recorded in this workspace yet.
            </p>
          ) : (
            <ul className="divide-y divide-white/[0.08]">
              {decisions.map((d) => (
                <li key={d.id} className="py-3.5 flex flex-wrap items-center justify-between gap-4">
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="text-sm text-white/90">{d.reason}</div>
                    <div className="flex items-center gap-3">
                      <div className="h-1 w-24 bg-white/10 overflow-hidden">
                        <div
                          className={`h-full transition-all duration-500 ${
                            d.drift_score >= 60
                              ? 'bg-[#d44c4c]'
                              : d.drift_score >= 30
                                ? 'bg-[#e0a83e]'
                                : 'bg-[#68cad4]'
                          }`}
                          style={{ width: `${Math.min(100, Math.max(0, d.drift_score))}%` }}
                        />
                      </div>
                      <span className="text-[11px] font-mono text-white/45 tabular-nums">
                        Drift {d.drift_score}/100
                      </span>
                    </div>
                  </div>
                  <Badge
                    variant={
                      d.verdict === 'allow'
                        ? 'verified'
                        : d.verdict === 'deny'
                          ? 'blocked'
                          : 'review'
                    }
                  >
                    {d.verdict}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
