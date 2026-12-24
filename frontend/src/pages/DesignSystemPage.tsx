import { lazy, Suspense, useState } from 'react'
import { motion } from 'framer-motion'
import { ShieldCheck, ShieldAlert, Lock, Activity, Terminal, Layers } from 'lucide-react'
import { Navbar } from '@/components/layout/Navbar'
import { Footer } from '@/components/layout/Footer'
import { Container } from '@/components/ui/Container'
import { Section } from '@/components/ui/Section'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Badge } from '@/components/ui/Badge'
import { Icon } from '@/components/ui/Icon'
import type { VerdictMode } from '@/components/three/OqoBeadCapsuleScene'
import { fadeUpVariants, staggerContainerVariants } from '@/lib/motion'

const OqoBeadCapsuleScene = lazy(() => import('@/components/three/OqoBeadCapsuleScene'))

const COLOR_TOKENS = [
  { name: 'Studio Silver', hex: '#C8C9CB', className: 'bg-[#c8c9cb] border-black/15' },
  { name: 'Paper Alabaster', hex: '#E4E6E7', className: 'bg-[#e4e6e7] border-black/15' },
  { name: 'Jet Ink', hex: '#050707', className: 'bg-[#050707] border-white/20' },
  { name: 'Deep Petrol', hex: '#002125', className: 'bg-[#002125] border-white/20' },
  { name: 'OQO Teal', hex: '#2F94A0', className: 'bg-[#2f94a0] border-[#68cad4]/50' },
  { name: 'Luminous Cyan', hex: '#68CAD4', className: 'bg-[#68cad4] border-white/30' },
]

export function DesignSystemPage() {
  const [verdict, setVerdict] = useState<VerdictMode>('allow')
  const [replayKey, setReplayKey] = useState(0)

  return (
    <div className="min-h-screen bg-[#00171a] text-slate-100">
      <Navbar />

      <main>
        <Section spacing="md">
          <Container>
            <motion.div
              variants={staggerContainerVariants}
              initial="hidden"
              animate="visible"
              className="max-w-3xl"
            >
              <motion.div variants={fadeUpVariants} className="mb-4">
                <Badge variant="violet">OQO × AegisCI · Design System</Badge>
              </motion.div>
              <motion.h1
                variants={fadeUpVariants}
                className="text-4xl sm:text-5xl font-extrabold tracking-tight text-white"
              >
                Visual Identity & Foundations
              </motion.h1>
              <motion.p
                variants={fadeUpVariants}
                className="mt-4 text-base text-white/65 leading-relaxed"
              >
                Derived directly from the supplied OQO assets: studio silver canvas,
                luminous teal atmosphere, deep petrol (#002125) surfaces, Figtree display
                typography, and real-time glossy 3D bead capsule graphics.
              </motion.p>
            </motion.div>
          </Container>
        </Section>

        {/* Color Tokens */}
        <Section spacing="sm" bordered>
          <Container>
            <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7ce3ec] mb-6">
              Color Tokens
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
              {COLOR_TOKENS.map((token) => (
                <Card key={token.name} padding="sm">
                  <div className={`h-16 w-full border mb-3 ${token.className}`} />
                  <div className="text-sm font-semibold text-white">{token.name}</div>
                  <div className="text-xs font-mono text-white/50">{token.hex}</div>
                </Card>
              ))}
            </div>
          </Container>
        </Section>

        {/* Typography */}
        <Section spacing="sm" bordered>
          <Container>
            <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7ce3ec] mb-6">
              Typography Scale (Figtree)
            </h2>
            <Card className="space-y-4">
              <div className="text-5xl font-extrabold tracking-[-0.04em] text-white">
                AEGIS — Display 800
              </div>
              <div className="text-3xl font-bold tracking-[-0.03em] text-white">
                Section Heading — 700
              </div>
              <div className="text-xl font-semibold text-white/90">
                Module Title — 600
              </div>
              <div className="text-base font-normal text-white/70">
                Body Regular — 400. AegisCI verifies AI-agent actions against developer-approved
                intent contracts before execution.
              </div>
              <div className="text-xs font-mono text-[#7ce3ec]">
                Monospace Token — CTR-108 · sha256:9f4e...2a1c
              </div>
            </Card>
          </Container>
        </Section>

        {/* Buttons, Badges & Icons */}
        <Section spacing="sm" bordered>
          <Container className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card>
              <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-white/70 mb-4">
                Buttons
              </h3>
              <div className="flex flex-wrap gap-3">
                <Button variant="primary">Primary</Button>
                <Button variant="secondary">Secondary</Button>
                <Button variant="ghost">Ghost</Button>
                <Button variant="danger">Danger</Button>
              </div>
              <div className="flex flex-wrap items-center gap-3 mt-4 pt-4 border-t border-white/10">
                <Button size="sm">Small</Button>
                <Button size="md">Medium</Button>
                <Button size="lg">Large</Button>
              </div>
            </Card>

            <Card>
              <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-white/70 mb-4">
                Badges
              </h3>
              <div className="flex flex-wrap gap-2.5">
                <Badge variant="verified">Allow</Badge>
                <Badge variant="blocked">Deny</Badge>
                <Badge variant="review">Escalate</Badge>
                <Badge variant="violet">Teal</Badge>
                <Badge variant="neutral">Neutral</Badge>
              </div>
            </Card>

            <Card>
              <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-white/70 mb-4">
                Icon Tones
              </h3>
              <div className="flex items-center gap-4">
                <Icon icon={ShieldCheck} tone="emerald" size="lg" />
                <Icon icon={ShieldAlert} tone="rose" size="lg" />
                <Icon icon={Lock} tone="blue" size="lg" />
                <Icon icon={Activity} tone="violet" size="lg" />
                <Icon icon={Terminal} tone="amber" size="lg" />
                <Icon icon={Layers} tone="muted" size="lg" />
              </div>
            </Card>
          </Container>
        </Section>

        {/* Live 3D Bead Capsule Preview */}
        <Section spacing="sm" bordered>
          <Container>
            <Card
              variant="elevated"
              padding="none"
              className="overflow-hidden relative h-[380px] oqo-studio-canvas"
            >
              <div className="absolute top-4 left-5 z-10 flex items-center gap-2">
                {(['allow', 'deny', 'escalate'] as VerdictMode[]).map((v) => (
                  <button
                    key={v}
                    onClick={() => setVerdict(v)}
                    className={`px-3 py-1 text-[10px] font-bold uppercase tracking-[0.14em] cursor-pointer border transition-colors ${
                      verdict === v
                        ? 'bg-[#050707] text-white border-[#050707]'
                        : 'bg-white/40 text-[#050707] border-black/15 hover:bg-white/70'
                    }`}
                  >
                    {v}
                  </button>
                ))}
                <button
                  onClick={() => setReplayKey((k) => k + 1)}
                  className="px-3 py-1 text-[10px] font-bold uppercase tracking-[0.14em] bg-white/40 text-[#050707] border border-black/15 hover:bg-white/70 cursor-pointer"
                >
                  Replay Morph
                </button>
              </div>
              <Suspense
                fallback={
                  <div className="flex h-full w-full items-center justify-center text-xs font-mono uppercase tracking-[0.14em] text-[#050707]/60">
                    Loading 3D capsule…
                  </div>
                }
              >
                <OqoBeadCapsuleScene
                  verdict={verdict}
                  replayKey={replayKey}
                  activeFilter={verdict !== 'allow'}
                />
              </Suspense>
            </Card>
          </Container>
        </Section>
      </main>

      <Footer />
    </div>
  )
}
