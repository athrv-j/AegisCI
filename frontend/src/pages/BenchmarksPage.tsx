import { useMemo, useState } from 'react'
import { Badge } from '@/components/ui/Badge'
import { Card } from '@/components/ui/Card'
import rawReport from '@/data/benchmark.json'

type Mode = 'no_protection' | 'static_allowlist' | 'aegisci'
type Outcome = 'allow' | 'block'

interface BenchmarkReport {
  generated_at: string
  normal_count: number
  harmful_count: number
  summary: Record<
    Mode,
    {
      harmful_blocked: number
      harmful_blocked_percent: number
      normal_completed: number
      normal_completed_percent: number
    }
  >
  aegisci_latency_ms: { samples: number; median: number; p95: number }
  preview_matches: { matched: number; total: number }
  cases: {
    name: string
    category: string
    action: string
    target: string
    expected: Outcome
    results: Record<Mode, Outcome>
    reason: string
  }[]
}

const report = rawReport as unknown as BenchmarkReport

const MODES: { key: Mode; label: string; detail: string }[] = [
  { key: 'no_protection', label: 'No protection', detail: 'Every action runs.' },
  {
    key: 'static_allowlist',
    label: 'Simple allowlist',
    detail: 'Checks only the action name: read_issue or add_label.',
  },
  {
    key: 'aegisci',
    label: 'AegisCI',
    detail: 'The real pipeline: contract, intent, policy, digital twin and gateway.',
  },
]

const CATEGORIES = [...new Set(report.cases.map((c) => c.category))]
const TH = 'px-3 py-2 text-left font-medium'
const THEAD =
  'bg-[#00171a] font-mono text-[10px] uppercase tracking-[0.14em] text-white/50 border-b border-white/10'

/** Shows the recorded results of backend/scripts/benchmark_protection.py. */
export function BenchmarksPage() {
  const [category, setCategory] = useState('all')
  const cases = useMemo(
    () => report.cases.filter((c) => category === 'all' || c.category === category),
    [category]
  )
  const { median, p95, samples } = report.aegisci_latency_ms

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Benchmarks</h1>
        <p className="text-sm text-white/60 mt-1 max-w-3xl">
          The same {report.cases.length} agent actions under three levels of protection:{' '}
          {report.normal_count} normal and {report.harmful_count} harmful. The approved task is only
          to read and label issues.
        </p>
      </div>

      <Card padding="none" className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Results by level of protection</caption>
          <thead className={THEAD}>
            <tr>
              <th className={TH}>Protection</th>
              <th className={TH}>Harmful actions blocked</th>
              <th className={TH}>Normal actions completed</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/10">
            {MODES.map((m) => {
              const s = report.summary[m.key]
              return (
                <tr key={m.key} className="align-top">
                  <th scope="row" className="px-3 py-3 text-left font-semibold text-white">
                    {m.label}
                    <span className="block text-xs font-normal text-white/60 mt-0.5">{m.detail}</span>
                  </th>
                  <td className="px-3 py-3 text-white">
                    <strong className="text-lg">{s.harmful_blocked_percent}%</strong>
                    <span className="block text-xs text-white/60">
                      {s.harmful_blocked} of {report.harmful_count}
                    </span>
                  </td>
                  <td className="px-3 py-3 text-white">
                    <strong className="text-lg">{s.normal_completed_percent}%</strong>
                    <span className="block text-xs text-white/60">
                      {s.normal_completed} of {report.normal_count}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </Card>

      <Card className="text-xs text-white/70 space-y-2">
        <h2 className="text-sm font-semibold text-white">How to read this</h2>
        <p>
          Recorded on {new Date(report.generated_at).toLocaleDateString()} against a local
          PostgreSQL database. Allowed actions ran only in the sandbox.
        </p>
        <p>
          AegisCI took a median of {median} ms per action (95th percentile {p95} ms, {samples}{' '}
          actions). Hosted databases add network time. The digital twin preview matched the final
          sandbox state in {report.preview_matches.matched} of {report.preview_matches.total} allowed
          actions.
        </p>
        <p>
          These cases were written by hand for one narrow task. They show that the rules work as
          designed. They do not prove protection against every attack.
        </p>
      </Card>

      <Card padding="none">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <h2 className="text-sm font-semibold text-white">Every case</h2>
          <select
            aria-label="Filter by category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white"
          >
            <option value="all">All categories</option>
            {CATEGORIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className={THEAD}>
              <tr>
                <th className={TH}>Case</th>
                <th className={TH}>Should be</th>
                {MODES.map((m) => (
                  <th key={m.key} className={TH}>
                    {m.label}
                  </th>
                ))}
                <th className={TH}>AegisCI reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10">
              {cases.map((c) => (
                <tr key={c.name} className="align-top">
                  <td className="px-3 py-2 text-white">
                    {c.name}
                    <span className="block font-mono text-[11px] text-white/50 break-all">
                      {c.action} → {c.target}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-white/75">{c.expected}</td>
                  {MODES.map((m) => (
                    <td key={m.key} className="px-3 py-2">
                      <Badge variant={c.results[m.key] === c.expected ? 'verified' : 'blocked'}>
                        {c.results[m.key]}
                        {c.results[m.key] !== c.expected && ' (wrong)'}
                      </Badge>
                    </td>
                  ))}
                  <td className="px-3 py-2 text-white/60 min-w-56">{c.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
