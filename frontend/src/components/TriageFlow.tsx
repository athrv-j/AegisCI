import { useMemo, type ReactNode } from 'react'
import { MarkerType, Position, ReactFlow, type Edge, type Node } from '@xyflow/react'
import '@xyflow/react/dist/base.css'
import type { TriageRun } from '@/components/TriageDemoCard'

const ROW = 84
const TONES = {
  neutral: { border: '#c9b88f', background: '#fffdf8', line: '#a08c5c' },
  allow: { border: '#3f8f6b', background: '#eef7f1', line: '#3f8f6b' },
  deny: { border: '#b8453f', background: '#fbefed', line: '#b8453f' },
  escalate: { border: '#b07d1e', background: '#fcf5e4', line: '#b07d1e' },
}
const OUTCOME = {
  allow: 'Applied in sandbox',
  deny: 'Blocked',
  escalate: 'Waiting for a person',
}

/** Draws one finished triage run: issue, agent, each proposed action, checks and outcome. */
export default function TriageFlow({ run }: { run: TriageRun }) {
  const { nodes, edges } = useMemo(() => {
    const nodes: Node[] = []
    const edges: Edge[] = []
    const middle = ((run.steps.length - 1) * ROW) / 2

    const add = (id: string, x: number, y: number, tone: keyof typeof TONES, title: string, detail: ReactNode) =>
      nodes.push({
        id,
        position: { x, y },
        width: 180,
        height: 60,
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        data: {
          label: (
            <>
              <strong className="block truncate">{title}</strong>
              <span className="block truncate">{detail}</span>
            </>
          ),
        },
        style: {
          border: `1px solid ${TONES[tone].border}`,
          background: TONES[tone].background,
          color: '#181611',
          borderRadius: 8,
          padding: '10px 12px',
          fontSize: 12,
          textAlign: 'left',
        },
      })
    const link = (source: string, target: string, tone: keyof typeof TONES) =>
      edges.push({
        id: `${source}-${target}`,
        source,
        target,
        style: { stroke: TONES[tone].line, strokeWidth: 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, color: TONES[tone].line },
      })

    add('issue', 0, middle, 'neutral', `Issue #${run.issue.number}`, 'Untrusted text')
    add('agent', 225, middle, 'neutral', 'AI agent', 'Proposes actions')
    link('issue', 'agent', 'neutral')
    run.steps.forEach((s, i) => {
      const y = i * ROW
      const outcome = s.verdict === 'allow' && !s.applied_in_sandbox ? 'Not applied' : OUTCOME[s.verdict]
      add(`action-${s.step}`, 450, y, 'neutral', s.action_type, s.target_resource)
      add(`check-${s.step}`, 675, y, s.verdict, 'AegisCI checks', `Intent ${s.intent_outcome.toLowerCase()}`)
      add(`result-${s.step}`, 900, y, s.verdict, outcome, run.first_drift_step === s.step ? 'Drift starts here' : `Step ${s.step}`)
      link('agent', `action-${s.step}`, 'neutral')
      link(`action-${s.step}`, `check-${s.step}`, 'neutral')
      link(`check-${s.step}`, `result-${s.step}`, s.verdict)
    })
    return { nodes, edges }
  }, [run])

  return (
    <div className="overflow-x-auto border border-white/10" role="group" aria-label="Triage flow diagram">
      <div style={{ minWidth: 860, height: run.steps.length * ROW + 40 }}>
        <ReactFlow
          key={run.run_ref}
          nodes={nodes}
          edges={edges}
          fitView
          fitViewOptions={{ padding: '20px' }}
          style={{ background: 'transparent' }}
          minZoom={0.2}
          maxZoom={1}
          nodesDraggable={false}
          nodesConnectable={false}
          nodesFocusable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          panOnDrag={false}
          zoomOnScroll={false}
          zoomOnPinch={false}
          zoomOnDoubleClick={false}
          preventScrolling={false}
        />
      </div>
    </div>
  )
}
