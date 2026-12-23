import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { animate, motion, useReducedMotion } from 'framer-motion'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ArrowUpRight, Loader2, RefreshCw } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { apiRequest, ApiError } from '@/lib/api'
import { AEGIS_EASE } from '@/lib/motion'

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
      { stage: 'Twins', count: counts.simulations },
      { stage: 'Approvals', count: counts.pendingApprovals },
      { stage: 'Dry-runs', count: counts.executions },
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
    { key: 'contracts', label: 'Intent contracts', hint: 'Scoped task rules', value: counts.contracts, to: '/app/contracts' },
    { key: 'agents', label: 'Registered agents', hint: 'API-key authenticated', value: counts.agents, to: '/app/agent-lab' },
    { key: 'repos', label: 'Repositories', hint: 'Connected & selected', value: counts.repositories, to: '/app/github' },
    { key: 'decisions', label: 'Security decisions', hint: `${counts.pendingApprovals} pending approval`, value: counts.decisions, to: '/app/policies' },
  ]

  return (
    <div className="space-y-6">
      {/* Editorial Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[30px] font-bold tracking-[-0.035em] text-[#0b0f12] leading-tight">
            Overview
          </h1>
          <p className="text-[14px] text-[#5c6770] mt-1">
            {activeWorkspace ? activeWorkspace.name : 'Workspace'} summary from live PostgreSQL records.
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
          className="rounded-xl border border-[#fecdca] bg-[#fef3f2] px-4 py-3 text-[13px] text-[#b42318]"
        >
          {error}
        </div>
      )}

      {/* Unified Hairline Metric Strip (Stripe / Mercury style — clean, calm, spacious) */}
      <div className="rounded-2xl border border-[#0a0d0e]/[0.08] bg-white shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)] overflow-hidden">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[#0a0d0e]/[0.07]">
          {kpis.map((kpi) => (
            <Link
              key={kpi.key}
              to={kpi.to}
              className="group p-6 transition-colors hover:bg-[#f8f9fa] flex flex-col justify-between gap-4"
            >
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-medium text-[#525d66]">{kpi.label}</span>
                <ArrowUpRight className="h-4 w-4 text-[#b0b8c0] group-hover:text-[#0e6b78] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all" />
              </div>
              <div>
                <div className="text-[36px] font-bold tracking-[-0.045em] text-[#0b0f12] leading-none">
                  {loading ? (
                    <span className="text-[#c5ccd3]">—</span>
                  ) : (
                    <AnimatedCount value={kpi.value} />
                  )}
                </div>
                <div className="text-[12px] text-[#7c8791] mt-2">{kpi.hint}</div>
              </div>
            </Link>
          ))}
        </div>
      </div>

      {/* Main Analytics Bento */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 rounded-2xl border border-[#0a0d0e]/[0.08] bg-white p-6 shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)]">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-6">
            <div>
              <h2 className="text-[15px] font-semibold text-[#0b0f12]">Pipeline activity</h2>
              <p className="text-[12.5px] text-[#6d7882] mt-0.5">
                Live record count across every AegisCI stage
              </p>
            </div>
            <Link
              to="/app/audit"
              className="text-[12.5px] font-medium text-[#0e6b78] hover:underline"
            >
              Open audit log →
            </Link>
          </div>
          <div className="h-[240px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={pipelineChartData} margin={{ top: 8, right: 6, left: -24, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#eceff2" strokeDasharray="3 3" />
                <XAxis
                  dataKey="stage"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#6c7781', fontSize: 12 }}
                />
                <YAxis
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#88939d', fontSize: 11.5 }}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(0,33,37,0.04)' }}
                  contentStyle={{
                    backgroundColor: '#002125',
                    border: 'none',
                    borderRadius: '10px',
                    fontSize: '12px',
                    color: '#ffffff',
                    boxShadow: '0 8px 24px rgba(0,33,37,0.22)',
                  }}
                  itemStyle={{ color: '#87cad1' }}
                />
                <Bar dataKey="count" radius={[6, 6, 0, 0]} maxBarSize={40}>
                  {pipelineChartData.map((entry) => (
                    <Cell
                      key={entry.stage}
                      fill={entry.count > 0 ? '#002125' : '#e6eaee'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-4 rounded-2xl border border-[#0a0d0e]/[0.08] bg-white p-6 shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)] flex flex-col justify-between gap-6">
          <div>
            <h2 className="text-[15px] font-semibold text-[#0b0f12]">Verdict breakdown</h2>
            <p className="text-[12.5px] text-[#6d7882] mt-0.5">
              Latest {decisions.length} policy decision{decisions.length === 1 ? '' : 's'}
            </p>
            <div className="mt-6 space-y-4">
              {[
                { label: 'Allow', count: verdictBreakdown.allow, color: '#0d8a5a' },
                { label: 'Escalate', count: verdictBreakdown.escalate, color: '#d97706' },
                { label: 'Deny', count: verdictBreakdown.deny, color: '#c9342c' },
              ].map((item) => {
                const pct =
                  verdictBreakdown.total > 0
                    ? Math.round((item.count / verdictBreakdown.total) * 100)
                    : 0
                return (
                  <div key={item.label} className="space-y-1.5">
                    <div className="flex items-center justify-between text-[13px]">
                      <span className="font-medium text-[#2c363e]">{item.label}</span>
                      <span className="text-[12px] text-[#6d7882] tabular-nums">
                        {item.count} ({pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-[#eef1f4] overflow-hidden">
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
            className="flex items-center justify-between rounded-xl border border-[#0a0d0e]/[0.08] bg-[#f7f8fa] px-4 py-3 text-[12.5px] hover:bg-[#eff2f5] transition-colors"
          >
            <span className="font-medium text-[#3b464f]">Audit chain status</span>
            <Badge
              variant={auditIntact === null ? 'neutral' : auditIntact ? 'verified' : 'blocked'}
            >
              {auditIntact === null ? 'Checking' : auditIntact ? 'Intact' : 'Issue'}
            </Badge>
          </Link>
        </div>
      </div>

      {/* Activity Lists */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="rounded-2xl border border-[#0a0d0e]/[0.08] bg-white overflow-hidden shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)]">
          <div className="flex items-center justify-between px-6 py-4 border-b border-[#0a0d0e]/[0.06]">
            <h2 className="text-[15px] font-semibold text-[#0b0f12]">Action proposals</h2>
            <Link
              to="/app/agent-lab"
              className="text-[12.5px] font-medium text-[#0e6b78] hover:underline"
            >
              Agent Lab →
            </Link>
          </div>
          {loading ? (
            <div className="px-6 py-12 text-center text-[13px] text-[#7c8791]">Loading…</div>
          ) : proposals.length === 0 ? (
            <div className="px-6 py-12 text-center text-[13px] text-[#7c8791]">
              No proposals yet. Run a task in Agent Lab to see live checks here.
            </div>
          ) : (
            <ul className="divide-y divide-[#0a0d0e]/[0.06]">
              {proposals.map((p) => (
                <li
                  key={p.id}
                  className="px-6 py-4 flex items-center justify-between gap-4 hover:bg-[#f8f9fb] transition-colors"
                >
                  <div className="min-w-0">
                    <div className="text-[13.5px] font-medium text-[#0b0f12] truncate">
                      {p.summary}
                    </div>
                    <div className="font-mono text-[11.5px] text-[#6d7882] truncate mt-0.5">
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

        <div className="rounded-2xl border border-[#0a0d0e]/[0.08] bg-white overflow-hidden shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)]">
          <div className="flex items-center justify-between px-6 py-4 border-b border-[#0a0d0e]/[0.06]">
            <h2 className="text-[15px] font-semibold text-[#0b0f12]">Security decisions</h2>
            <Link
              to="/app/policies"
              className="text-[12.5px] font-medium text-[#0e6b78] hover:underline"
            >
              Policy Engine →
            </Link>
          </div>
          {loading ? (
            <div className="px-6 py-12 text-center text-[13px] text-[#7c8791]">Loading…</div>
          ) : decisions.length === 0 ? (
            <div className="px-6 py-12 text-center text-[13px] text-[#7c8791]">
              No decisions yet. Evaluate a proposal in Policy Engine.
            </div>
          ) : (
            <ul className="divide-y divide-[#0a0d0e]/[0.06]">
              {decisions.map((d) => (
                <li
                  key={d.id}
                  className="px-6 py-4 flex items-center justify-between gap-4 hover:bg-[#f8f9fb] transition-colors"
                >
                  <div className="min-w-0 flex-1">
                    <div className="text-[13.5px] font-medium text-[#0b0f12] truncate">
                      {d.reason}
                    </div>
                    <div className="mt-1.5 flex items-center gap-2.5">
                      <div className="h-1.5 w-24 rounded-full bg-[#eef1f4] overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(100, Math.max(0, d.drift_score))}%`,
                            backgroundColor:
                              d.drift_score >= 60
                                ? '#c9342c'
                                : d.drift_score >= 30
                                  ? '#d97706'
                                  : '#0d8a5a',
                          }}
                        />
                      </div>
                      <span className="text-[11.5px] text-[#6d7882] tabular-nums">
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
