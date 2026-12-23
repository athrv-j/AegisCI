import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { animate, motion, useReducedMotion } from 'framer-motion'
import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  ArrowUpRight,
  Bot,
  FileCheck2,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'
import { AEGIS_EASE, fadeUpVariants, staggerContainerVariants } from '@/lib/motion'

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

function AnimatedCount({ value }: { value: number }) {
  const prefersReducedMotion = Boolean(useReducedMotion())
  const [display, setDisplay] = useState(value)
  const prevRef = useRef(value)

  useEffect(() => {
    if (prefersReducedMotion) {
      prevRef.current = value
      setDisplay(value)
      return
    }
    const controls = animate(prevRef.current, value, {
      duration: 0.55,
      ease: AEGIS_EASE,
      onUpdate: (latest) => setDisplay(Math.round(latest)),
    })
    prevRef.current = value
    return () => controls.stop()
  }, [value, prefersReducedMotion])

  return <span className="tabular-nums">{display}</span>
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
    void loadWorkspaceData()
  }, [loadWorkspaceData])

  const pipelineChartData = useMemo(
    () => [
      { stage: 'Contracts', count: counts.contracts },
      { stage: 'Agents', count: counts.agents },
      { stage: 'Decisions', count: counts.decisions },
      { stage: 'Simulations', count: counts.simulations },
      { stage: 'Approvals', count: counts.pendingApprovals },
      { stage: 'Executions', count: counts.executions },
      { stage: 'Receipts', count: counts.auditReceipts },
    ],
    [counts]
  )

  const verdictBreakdown = useMemo(() => {
    const allow = decisions.filter((d) => d.verdict === 'allow').length
    const escalate = decisions.filter((d) => d.verdict === 'escalate').length
    const deny = decisions.filter((d) => d.verdict === 'deny').length
    return { allow, escalate, deny, total: allow + escalate + deny }
  }, [decisions])

  const kpis = [
    { key: 'contracts', label: 'Intent contracts', value: counts.contracts, icon: FileCheck2, to: '/app/contracts' },
    { key: 'agents', label: 'Registered agents', value: counts.agents, icon: Bot, to: '/app/agent-lab' },
    { key: 'repos', label: 'Repositories', value: counts.repositories, icon: ShieldCheck, to: '/app/github' },
    { key: 'decisions', label: 'Security decisions', value: counts.decisions, icon: ShieldAlert, to: '/app/policies' },
  ]

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 pb-1">
        <div>
          <h1 className="text-[26px] font-semibold tracking-[-0.03em] text-[#f3efe7]">Overview</h1>
          <p className="text-[13.5px] text-[#9c9b97] mt-0.5">
            {activeWorkspace ? activeWorkspace.name : 'Workspace'} · live runtime security activity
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
          className="rounded-xl border border-[#e05d5d]/25 bg-[#e05d5d]/10 px-4 py-3 text-xs text-[#f09b9b]"
        >
          {error}
        </div>
      )}

      {/* Clean KPI Row */}
      <motion.div
        variants={staggerContainerVariants}
        initial="hidden"
        animate="visible"
        className="grid grid-cols-2 lg:grid-cols-4 gap-3.5"
      >
        {kpis.map((kpi) => {
          const Icon = kpi.icon
          return (
            <motion.div key={kpi.key} variants={fadeUpVariants}>
              <Link
                to={kpi.to}
                className="group block rounded-xl border border-[#f3efe7]/[0.075] bg-[#131519] p-5 shadow-[inset_0_1px_0_rgba(243,239,231,0.045)] transition-[border-color,background-color] duration-200 hover:border-[#d49a6a]/35 hover:bg-[#171a20]"
              >
                <div className="flex items-center justify-between text-[#8f8e88]">
                  <span className="text-[12.5px] font-medium">{kpi.label}</span>
                  <Icon className="h-4 w-4 text-[#70716e] group-hover:text-[#d49a6a] transition-colors" />
                </div>
                <div className="mt-4 flex items-baseline justify-between">
                  <span className="text-[32px] font-semibold leading-none tracking-[-0.04em] text-[#f3efe7]">
                    {loading ? <span className="text-white/25">—</span> : <AnimatedCount value={kpi.value} />}
                  </span>
                  <ArrowUpRight className="h-3.5 w-3.5 text-white/20 group-hover:text-[#8a939a] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all" />
                </div>
              </Link>
            </motion.div>
          )
        })}
      </motion.div>

      {/* Real Data Visualization Row (Recharts — uses actual live Neon counts) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl border border-white/[0.07] bg-[#0f1214] p-5 sm:p-6 shadow-[inset_0_1px_0_rgba(255,255,255,0.035)]">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h2 className="text-[14px] font-semibold text-white">Pipeline records</h2>
              <p className="text-[12px] text-[#757d84] mt-0.5">
                Stored entries across each security stage
              </p>
            </div>
            <Link
              to="/app/audit"
              className="text-[12px] text-[#8a939a] hover:text-white transition-colors"
            >
              Audit log →
            </Link>
          </div>
          <div className="h-[220px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={pipelineChartData} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                <XAxis
                  dataKey="stage"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#757d84', fontSize: 11 }}
                />
                <YAxis
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#626970', fontSize: 11 }}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(255,255,255,0.03)' }}
                  contentStyle={{
                    backgroundColor: '#15191c',
                    border: '1px solid rgba(255,255,255,0.1)',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#f2f4f5',
                  }}
                />
                <Bar dataKey="count" radius={[5, 5, 0, 0]} maxBarSize={36}>
                  {pipelineChartData.map((entry, idx) => (
                    <Cell
                      key={entry.stage}
                      fill={
                        entry.count > 0
                          ? idx % 2 === 0
                            ? '#4ba8b0'
                            : '#d49a6a'
                          : 'rgba(243,239,231,0.06)'
                      }
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Verdict Breakdown & Audit Health */}
        <div className="lg:col-span-4 rounded-xl border border-white/[0.07] bg-[#0f1214] p-5 sm:p-6 shadow-[inset_0_1px_0_rgba(255,255,255,0.035)] flex flex-col justify-between gap-5">
          <div>
            <h2 className="text-[14px] font-semibold text-white">Recent verdicts</h2>
            <p className="text-[12px] text-[#757d84] mt-0.5">
              Based on latest {decisions.length} decision{decisions.length === 1 ? '' : 's'}
            </p>
            <div className="mt-5 space-y-3.5">
              {[
                { label: 'Allow', count: verdictBreakdown.allow, color: '#4dbd8c' },
                { label: 'Escalate', count: verdictBreakdown.escalate, color: '#d9a04e' },
                { label: 'Deny', count: verdictBreakdown.deny, color: '#d96c6c' },
              ].map((item) => {
                const pct =
                  verdictBreakdown.total > 0
                    ? Math.round((item.count / verdictBreakdown.total) * 100)
                    : 0
                return (
                  <div key={item.label} className="space-y-1.5">
                    <div className="flex items-center justify-between text-[12.5px]">
                      <span className="text-[#c5cbd0]">{item.label}</span>
                      <span className="font-mono text-[11.5px] text-[#8a939a] tabular-nums">
                        {item.count} · {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-white/[0.06] overflow-hidden">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: `${pct}%` }}
                        transition={{ duration: 0.55, ease: AEGIS_EASE }}
                        className="h-full rounded-full"
                        style={{ backgroundColor: item.color }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          <Link
            to="/app/audit"
            className="flex items-center justify-between rounded-lg border border-white/[0.07] bg-[#14181b] px-3.5 py-2.5 text-[12px] hover:border-white/[0.15] transition-colors"
          >
            <span className="text-[#9ca3a8]">Audit chain integrity</span>
            <Badge
              variant={auditIntact === null ? 'neutral' : auditIntact ? 'verified' : 'blocked'}
            >
              {auditIntact === null ? 'Checking' : auditIntact ? 'Intact' : 'Issue'}
            </Badge>
          </Link>
        </div>
      </div>

      {/* Recent Activity Split */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {/* Recent Action Proposals */}
        <div className="rounded-xl border border-white/[0.07] bg-[#0f1214] overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.035)]">
          <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.06]">
            <h2 className="text-[14px] font-semibold text-white">Action proposals</h2>
            <Link
              to="/app/agent-lab"
              className="text-[12px] text-[#8a939a] hover:text-white transition-colors"
            >
              Agent Lab →
            </Link>
          </div>
          {loading ? (
            <div className="px-5 py-10 text-center text-xs text-[#6d757c]">Loading…</div>
          ) : proposals.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[#6d757c]">
              No proposals yet. Run a task in Agent Lab to inspect live checks.
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.05]">
              {proposals.map((p) => (
                <li
                  key={p.id}
                  className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-white/[0.02] transition-colors"
                >
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-[#e6e8ea] truncate">
                      {p.summary}
                    </div>
                    <div className="font-mono text-[11px] text-[#6d757c] truncate mt-0.5">
                      {p.tool_name}
                      {p.target_path ? ` · ${p.target_path}` : ''}
                    </div>
                  </div>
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
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Recent Security Decisions */}
        <div className="rounded-xl border border-white/[0.07] bg-[#0f1214] overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.035)]">
          <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.06]">
            <h2 className="text-[14px] font-semibold text-white">Security decisions</h2>
            <Link
              to="/app/policies"
              className="text-[12px] text-[#8a939a] hover:text-white transition-colors"
            >
              Policy Engine →
            </Link>
          </div>
          {loading ? (
            <div className="px-5 py-10 text-center text-xs text-[#6d757c]">Loading…</div>
          ) : decisions.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[#6d757c]">
              No decisions yet. Evaluate a proposal in Policy Engine.
            </div>
          ) : (
            <ul className="divide-y divide-white/[0.05]">
              {decisions.map((d) => (
                <li
                  key={d.id}
                  className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-white/[0.02] transition-colors"
                >
                  <div className="min-w-0 flex-1">
                    <div className="text-[13px] font-medium text-[#e6e8ea] truncate">
                      {d.reason}
                    </div>
                    <div className="mt-1.5 flex items-center gap-2.5">
                      <div className="h-1 w-20 rounded-full bg-white/[0.07] overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(100, Math.max(0, d.drift_score))}%`,
                            backgroundColor:
                              d.drift_score >= 60
                                ? '#e05d5d'
                                : d.drift_score >= 30
                                  ? '#e0a63b'
                                  : '#2fb37c',
                          }}
                        />
                      </div>
                      <span className="font-mono text-[11px] text-[#6d757c] tabular-nums">
                        drift {d.drift_score}/100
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
