import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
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
  ArrowRight,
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
      duration: 0.5,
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
  const navigate = useNavigate()
  const canRunTriage = ['owner', 'admin', 'developer'].includes(activeWorkspace?.role ?? '')
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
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
    setLoaded(false)
    setError('')
    const base = `/api/v1/workspaces/${activeWorkspace.id}`
    const opts = { accessToken, workspaceId: activeWorkspace.id }

    try {
      const overview = await apiRequest<OverviewSummaryPayload>(`${base}/overview`, opts)
      setCounts(overview.counts)
      setAuditIntact(overview.audit_intact)
      setProposals(overview.proposals)
      setDecisions(overview.decisions)
      setLoaded(true)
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
          <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-[#181611]">Overview</h1>
          <p className="text-[13.5px] text-[#6a6254] mt-0.5">
            {activeWorkspace ? activeWorkspace.name : 'Workspace'} · live runtime security command centre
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
          className="rounded-xl border border-[#b93a3a]/25 bg-[#b93a3a]/8 px-4 py-3 text-xs text-[#8f2929]"
        >
          {error}
        </div>
      )}

      {loaded && counts.decisions === 0 && canRunTriage && (
        <section
          aria-labelledby="first-run-title"
          className="flex flex-wrap items-center justify-between gap-5 rounded-xl border border-[#b89244]/40 bg-[#fdf8ec] p-5 sm:p-6"
        >
          <div className="max-w-xl">
            <h2 id="first-run-title" className="text-[18px] font-semibold tracking-[-0.02em] text-[#181611]">
              See AegisCI stop an attack
            </h2>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-[13px] text-[#5b5346]">
              <li>Set up the demo with one click. Everything in it is fictional.</li>
              <li>Run a normal issue and watch its actions get checked.</li>
              <li>Run the issue with a hidden instruction and see it blocked.</li>
            </ol>
          </div>
          <Button onClick={() => navigate('/app/agent-lab#triage')}>
            Run your first protected triage
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </section>
      )}

      {/* KPI Row — Soft Pearl Cards + Delicate Champagne Gold Borders */}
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
                className="group relative block overflow-hidden rounded-xl border border-[#b89244]/22 bg-gradient-to-b from-white to-[#fcfaf6] p-5 shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(24,20,14,0.04),0_10px_28px_rgba(140,108,42,0.06)] transition-[border-color,transform,box-shadow] duration-200 hover:-translate-y-0.5 hover:border-[#b89244]/48 hover:shadow-[0_12px_32px_rgba(165,125,44,0.11)]"
              >
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 top-0 h-[1.5px] bg-gradient-to-r from-transparent via-[#c9a456]/80 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-250"
                />
                <div className="flex items-center justify-between text-[#6d6455]">
                  <span className="text-[12.5px] font-medium">{kpi.label}</span>
                  <Icon className="h-4 w-4 text-[#a88234] transition-transform duration-200 group-hover:scale-110" />
                </div>
                <div className="mt-4 flex items-baseline justify-between">
                  <span className="text-[32px] font-semibold leading-none tracking-[-0.04em] text-[#181611]">
                    {loading ? <span className="text-[#b5ac9b]">—</span> : <AnimatedCount value={kpi.value} />}
                  </span>
                  <ArrowUpRight className="h-3.5 w-3.5 text-[#b5a47d] group-hover:text-[#8f6a1e] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all" />
                </div>
              </Link>
            </motion.div>
          )
        })}
      </motion.div>

      {/* Pipeline Bar Chart & Recent Verdicts */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl border border-[#b89244]/22 bg-gradient-to-b from-white to-[#fcfaf6] p-5 sm:p-6 shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(24,20,14,0.04),0_10px_28px_rgba(140,108,42,0.06)]">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h2 className="text-[14.5px] font-semibold text-[#181611]">Pipeline records</h2>
              <p className="text-[12px] text-[#756c5c] mt-0.5">
                Live entries recorded across each security stage
              </p>
            </div>
            <Link
              to="/app/audit"
              className="text-[12px] font-medium text-[#8f6a1e] hover:text-[#5c4310] transition-colors"
            >
              Audit log →
            </Link>
          </div>
          <div className="h-[225px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={pipelineChartData} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                <XAxis
                  dataKey="stage"
                  axisLine={{ stroke: 'rgba(176,138,62,0.2)' }}
                  tickLine={false}
                  tick={{ fill: '#6d6455', fontSize: 11 }}
                />
                <YAxis
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#8a8172', fontSize: 11 }}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(184,146,68,0.08)' }}
                  itemStyle={{ color: '#f3efe4' }}
                  contentStyle={{
                    backgroundColor: '#181715',
                    border: '1px solid rgba(201,164,86,0.42)',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#f3efe4',
                    boxShadow: '0 8px 24px rgba(24,20,14,0.18)',
                  }}
                />
                <Bar dataKey="count" radius={[5, 5, 0, 0]} maxBarSize={36}>
                  {pipelineChartData.map((entry, idx) => (
                    <Cell
                      key={entry.stage}
                      fill={
                        entry.count > 0
                          ? idx % 3 === 0
                            ? '#b08834'
                            : idx % 3 === 1
                              ? '#d1b063'
                              : '#7a7264'
                          : 'rgba(176,138,62,0.14)'
                      }
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Verdict Breakdown & Audit Integrity */}
        <div className="lg:col-span-4 rounded-xl border border-[#b89244]/22 bg-gradient-to-b from-white to-[#fcfaf6] p-5 sm:p-6 shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(24,20,14,0.04),0_10px_28px_rgba(140,108,42,0.06)] flex flex-col justify-between gap-5">
          <div>
            <h2 className="text-[14.5px] font-semibold text-[#181611]">Recent verdicts</h2>
            <p className="text-[12px] text-[#756c5c] mt-0.5">
              Latest {decisions.length} decision{decisions.length === 1 ? '' : 's'}
            </p>
            <div className="mt-5 space-y-3.5">
              {[
                { label: 'Allow', count: verdictBreakdown.allow, color: '#237558' },
                { label: 'Escalate', count: verdictBreakdown.escalate, color: '#b5842a' },
                { label: 'Deny', count: verdictBreakdown.deny, color: '#a63a3a' },
              ].map((item) => {
                const pct =
                  verdictBreakdown.total > 0
                    ? Math.round((item.count / verdictBreakdown.total) * 100)
                    : 0
                return (
                  <div key={item.label} className="space-y-1.5">
                    <div className="flex items-center justify-between text-[12.5px]">
                      <span className="font-medium text-[#3f392f]">{item.label}</span>
                      <span className="font-mono text-[11.5px] text-[#756c5c] tabular-nums">
                        {item.count} · {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-[#ebe4d4] overflow-hidden">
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
            className="flex items-center justify-between rounded-lg border border-[#b89244]/24 bg-[#f7f3ea] px-3.5 py-2.5 text-[12px] hover:border-[#b89244]/50 transition-colors"
          >
            <span className="font-medium text-[#4f483b]">Audit chain integrity</span>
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
        {/* Action Proposals */}
        <div className="rounded-xl border border-[#b89244]/22 bg-gradient-to-b from-white to-[#fcfaf6] overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(24,20,14,0.04),0_10px_28px_rgba(140,108,42,0.06)]">
          <div className="flex items-center justify-between px-5 py-4 border-b border-[#b89244]/16">
            <h2 className="text-[14.5px] font-semibold text-[#181611]">Action proposals</h2>
            <Link
              to="/app/agent-lab"
              className="text-[12px] font-medium text-[#8f6a1e] hover:text-[#5c4310] transition-colors"
            >
              Agent Lab →
            </Link>
          </div>
          {loading ? (
            <div className="px-5 py-10 text-center text-xs text-[#756c5c]">Loading…</div>
          ) : proposals.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[#756c5c]">
              No proposals yet. Run a task in Agent Lab to inspect live checks.
            </div>
          ) : (
            <ul className="divide-y divide-[#b89244]/14">
              {proposals.map((p) => (
                <li
                  key={p.id}
                  className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-[#b89244]/[0.05] transition-colors"
                >
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-[#181611] truncate">
                      {p.summary}
                    </div>
                    <div className="font-mono text-[11px] text-[#756c5c] truncate mt-0.5">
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

        {/* Security Decisions */}
        <div className="rounded-xl border border-[#b89244]/22 bg-gradient-to-b from-white to-[#fcfaf6] overflow-hidden shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_1px_2px_rgba(24,20,14,0.04),0_10px_28px_rgba(140,108,42,0.06)]">
          <div className="flex items-center justify-between px-5 py-4 border-b border-[#b89244]/16">
            <h2 className="text-[14.5px] font-semibold text-[#181611]">Security decisions</h2>
            <Link
              to="/app/policies"
              className="text-[12px] font-medium text-[#8f6a1e] hover:text-[#5c4310] transition-colors"
            >
              Policy Engine →
            </Link>
          </div>
          {loading ? (
            <div className="px-5 py-10 text-center text-xs text-[#756c5c]">Loading…</div>
          ) : decisions.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[#756c5c]">
              No decisions yet. Evaluate a proposal in Policy Engine.
            </div>
          ) : (
            <ul className="divide-y divide-[#b89244]/14">
              {decisions.map((d) => (
                <li
                  key={d.id}
                  className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-[#b89244]/[0.05] transition-colors"
                >
                  <div className="min-w-0 flex-1">
                    <div className="text-[13px] font-medium text-[#181611] truncate">
                      {d.reason}
                    </div>
                    <div className="mt-1.5 flex items-center gap-2.5">
                      <div className="h-1 w-20 rounded-full bg-[#ebe4d4] overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(100, Math.max(0, d.drift_score))}%`,
                            backgroundColor:
                              d.drift_score >= 60
                                ? '#a63a3a'
                                : d.drift_score >= 30
                                  ? '#b5842a'
                                  : '#237558',
                          }}
                        />
                      </div>
                      <span className="font-mono text-[11px] text-[#756c5c] tabular-nums">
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
