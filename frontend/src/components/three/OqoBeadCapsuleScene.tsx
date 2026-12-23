import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Environment, Lightformer } from '@react-three/drei'
import * as THREE from 'three'

export type VerdictMode = 'allow' | 'deny' | 'escalate'

// Capsule coordinates in rig space — calibrated to fill the glass pill cleanly with zero edge clipping
const CAPSULE_LEFT = -3.95
const CAPSULE_RIGHT = 4.82
const CAPSULE_HALF_H = 0.94
const CAPSULE_CAP_LEFT_CENTER = CAPSULE_LEFT + CAPSULE_HALF_H
const CAPSULE_CAP_RIGHT_CENTER = CAPSULE_RIGHT - CAPSULE_HALF_H

type QualityTier = {
  beadCount: number
  widthSegments: number
  heightSegments: number
  maxDpr: number
}

function getQualityTier(width: number): QualityTier {
  const nav = typeof navigator !== 'undefined' ? (navigator as Navigator & { deviceMemory?: number }) : undefined
  const cores = nav?.hardwareConcurrency ?? 4
  const memory = nav?.deviceMemory ?? 8

  if (width < 768 || cores <= 4 || memory <= 4) {
    return { beadCount: 950, widthSegments: 10, heightSegments: 8, maxDpr: 1.25 }
  }
  if (width >= 1280 && cores >= 8 && memory >= 8) {
    return { beadCount: 1900, widthSegments: 14, heightSegments: 12, maxDpr: 1.5 }
  }
  return { beadCount: 1550, widthSegments: 12, heightSegments: 10, maxDpr: 1.5 }
}

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

interface BeadSeed {
  sx: number
  sy: number
  sz: number
  u: number
  radial: number
  angle: number
  zSpread: number
  radius: number
  speed: number
  phase: number
  wobble: number
  paletteRoll: number
  accentSlot: number
  pad: number
  innerHalfH: number
  leftBound: number
  rightBound: number
}

const VERDICT_ACCENTS: Record<VerdictMode, string[]> = {
  allow: ['#b88d3a', '#d8b464', '#f2e2b6', '#faf7f0'],
  deny: ['#b83232', '#d44c4c', '#1f1c18', '#f3eee4'],
  escalate: ['#c4861e', '#e3b24c', '#5e4414', '#faf6ec'],
}

// Brushed metallic gold / champagne / pearl ivory / obsidian bead palette
const OQO_BASE_COLORS = [
  '#c9a456',
  '#b58c38',
  '#dfc07a',
  '#efe0b8',
  '#8c6720',
  '#5e4312',
  '#f4efe4',
  '#ffffff',
  '#151412',
]

function easeInOutCubic(t: number) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2
}

interface BeadSwarmProps {
  verdict: VerdictMode
  replayKey: number
  reducedMotion: boolean
  activeFilter: boolean
  tier: QualityTier
}

function BeadSwarm({ verdict, replayKey, reducedMotion, activeFilter, tier }: BeadSwarmProps) {
  const { beadCount, widthSegments, heightSegments } = tier
  const meshRef = useRef<THREE.InstancedMesh>(null)
  const introRef = useRef(0)
  const elapsedRef = useRef(0)
  const colorsSettledRef = useRef(false)
  const liveColorsRef = useRef<THREE.Color[]>([])
  const { viewport, pointer, invalidate } = useThree()

  // Reusable Object3D — zero allocations inside useFrame
  const dummy = useMemo(() => new THREE.Object3D(), [])

  const seeds = useMemo<BeadSeed[]>(() => {
    const rng = mulberry32(40921)
    const arr: BeadSeed[] = new Array(beadCount)
    for (let i = 0; i < beadCount; i++) {
      const theta = rng() * Math.PI * 2
      const phi = Math.acos(2 * rng() - 1)
      const shellBias = Math.pow(rng(), 0.42)
      const clusterLobe = 1 + 0.16 * Math.sin(theta * 3) * Math.cos(phi * 2.5)
      const sr = 1.95 * shellBias * clusterLobe
      const sx = sr * Math.sin(phi) * Math.cos(theta)
      const sy = sr * Math.sin(phi) * Math.sin(theta)
      const sz = sr * Math.cos(phi) * 0.85

      const uRaw = rng()
      const u =
        uRaw < 0.82
          ? Math.pow(rng(), 0.88) * 0.82
          : 0.74 + Math.pow(rng(), 0.74) * 0.26
      const radial = Math.pow(rng(), 0.5)
      const angle = rng() * Math.PI * 2
      const zSpread = (rng() - 0.5) * 0.76

      const rPick = rng()
      let radius = 0.072 + rng() * 0.06
      if (rPick > 0.88) radius = 0.138 + rng() * 0.034
      else if (rPick < 0.25) radius = 0.04 + rng() * 0.028

      const pad = radius * 1.04
      const innerHalfH = Math.max(0.16, CAPSULE_HALF_H - pad)

      arr[i] = {
        sx,
        sy,
        sz,
        u,
        radial,
        angle,
        zSpread,
        radius,
        speed: 0.042 + rng() * 0.075,
        phase: rng() * Math.PI * 2,
        wobble: 0.04 + rng() * 0.1,
        paletteRoll: rng(),
        accentSlot: rng(),
        pad,
        innerHalfH,
        leftBound: CAPSULE_LEFT + pad,
        rightBound: CAPSULE_RIGHT - pad,
      }
    }
    return arr
  }, [beadCount])

  const targetColors = useMemo(() => {
    const arr: THREE.Color[] = new Array(beadCount)
    const accents = VERDICT_ACCENTS[verdict]
    for (let i = 0; i < beadCount; i++) {
      const s = seeds[i]
      let hex: string
      if (activeFilter && s.accentSlot > 0.74) {
        hex = accents[Math.floor(s.paletteRoll * accents.length) % accents.length]
      } else {
        const r = s.paletteRoll
        if (r < 0.21) hex = OQO_BASE_COLORS[0]
        else if (r < 0.37) hex = OQO_BASE_COLORS[1]
        else if (r < 0.51) hex = OQO_BASE_COLORS[2]
        else if (r < 0.6) hex = OQO_BASE_COLORS[3]
        else if (r < 0.71) hex = OQO_BASE_COLORS[4]
        else if (r < 0.79) hex = OQO_BASE_COLORS[5]
        else if (r < 0.88) hex = OQO_BASE_COLORS[6]
        else if (r < 0.92) hex = OQO_BASE_COLORS[7]
        else hex = OQO_BASE_COLORS[8]
      }
      arr[i] = new THREE.Color(hex)
    }
    return arr
  }, [seeds, verdict, activeFilter, beadCount])

  useEffect(() => {
    introRef.current = 0
    elapsedRef.current = 0
    invalidate()
  }, [replayKey, invalidate])

  useEffect(() => {
    colorsSettledRef.current = false
    invalidate()
  }, [verdict, activeFilter, invalidate])

  useEffect(() => {
    const mesh = meshRef.current
    if (!mesh) return
    if (liveColorsRef.current.length !== beadCount) {
      liveColorsRef.current = targetColors.map((c) => c.clone())
    }
    for (let i = 0; i < beadCount; i++) {
      mesh.setColorAt(i, liveColorsRef.current[i])
    }
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true
    colorsSettledRef.current = false
    invalidate()
  }, [beadCount, targetColors, invalidate])

  const rigScale = Math.min(1.0, Math.max(0.45, viewport.width / 10.6))

  useFrame((_, rawDelta) => {
    const mesh = meshRef.current
    const liveColors = liveColorsRef.current
    if (!mesh || liveColors.length !== beadCount) return

    const dt = Math.min(rawDelta, 0.05)
    elapsedRef.current += dt

    // Always play sphere -> capsule intro morph smoothly (slightly gentler under reducedMotion)
    if (introRef.current < 1) {
      introRef.current = Math.min(1, introRef.current + dt * (reducedMotion ? 0.65 : 0.56))
    }

    const morph = easeInOutCubic(introRef.current)
    const t = elapsedRef.current
    const motionScale = reducedMotion ? 0.62 : 1.0
    const flowRate =
      (verdict === 'deny' ? 0.52 : verdict === 'escalate' ? 0.72 : 1.0) * motionScale

    const px = (pointer.x * viewport.width * 0.5) / rigScale
    const py = (pointer.y * viewport.height * 0.5) / rigScale
    const pointerActive =
      morph > 0.65 &&
      px > CAPSULE_LEFT - 1.2 &&
      px < CAPSULE_RIGHT + 1.2 &&
      Math.abs(py) < CAPSULE_HALF_H + 1.2

    const needColorCheck = !colorsSettledRef.current
    let colorDirty = false

    for (let i = 0; i < beadCount; i++) {
      const s = seeds[i]

      // ── Phase 1: Swirling 3D Sphere ──
      const spinAngle = t * (0.85 - morph * 0.5) + s.phase * 0.25
      const cosA = Math.cos(spinAngle)
      const sinA = Math.sin(spinAngle)
      const sxRot = s.sx * cosA - s.sz * sinA
      const szRot = s.sx * sinA + s.sz * cosA
      const syRot = s.sy + Math.sin(t * 1.4 + s.phase) * 0.06

      // ── Phase 2: Tightly bounded horizontal pill capsule ──
      const uFlow = (s.u + t * s.speed * flowRate * 0.62) % 1
      const cxBase = s.leftBound + (s.rightBound - s.leftBound) * uFlow

      let capYLimit = s.innerHalfH
      if (cxBase < CAPSULE_CAP_LEFT_CENTER) {
        const dx = CAPSULE_CAP_LEFT_CENTER - cxBase
        capYLimit = Math.sqrt(Math.max(0.002, s.innerHalfH * s.innerHalfH - dx * dx))
      } else if (cxBase > CAPSULE_CAP_RIGHT_CENTER) {
        const dx = cxBase - CAPSULE_CAP_RIGHT_CENTER
        capYLimit = Math.sqrt(Math.max(0.002, s.innerHalfH * s.innerHalfH - dx * dx))
      }

      const swirl = s.angle + t * (0.42 + s.speed * 1.35) * ((i & 1) === 0 ? 1 : -1)
      const cyRaw =
        Math.sin(swirl) * capYLimit * s.radial * 1.01 +
        Math.sin(t * 1.2 + s.phase) * s.wobble * 0.14
      const cyBase = cyRaw < -capYLimit ? -capYLimit : cyRaw > capYLimit ? capYLimit : cyRaw
      const czBase = Math.cos(swirl) * 0.44 * s.radial + s.zSpread * 0.18

      const tailFade = uFlow > 0.74 ? Math.max(0.38, Math.min(1, 1 - (uFlow - 0.74) * 2.0)) : 1
      const sizeMorph = 1.12 + (Math.max(0.42, tailFade) - 1.12) * morph

      let x = sxRot + (cxBase - sxRot) * morph
      let y = syRot + (cyBase - syRot) * morph
      let z = szRot + (czBase - szRot) * morph

      // Skip pointer repulsion math when cursor is outside capsule bounds
      if (pointerActive) {
        const dx = x - px
        const dy = y - py
        const distSq = dx * dx + dy * dy
        if (distSq < 1.5 && distSq > 0.0001) {
          const dist = Math.sqrt(distSq)
          const push = (1 - dist / 1.22) * 0.26
          const nx = x + (dx / dist) * push
          const ny = y + (dy / dist) * push
          x = nx < s.leftBound ? s.leftBound : nx > s.rightBound ? s.rightBound : nx
          y = ny < -capYLimit ? -capYLimit : ny > capYLimit ? capYLimit : ny
          z += push * 0.35
        }
      }

      dummy.position.set(x, y, z)
      dummy.scale.setScalar(s.radius * sizeMorph)
      dummy.updateMatrix()
      mesh.setMatrixAt(i, dummy.matrix)

      if (needColorCheck) {
        const cur = liveColors[i]
        const tgt = targetColors[i]
        if (
          Math.abs(cur.r - tgt.r) > 0.004 ||
          Math.abs(cur.g - tgt.g) > 0.004 ||
          Math.abs(cur.b - tgt.b) > 0.004
        ) {
          cur.lerp(tgt, 0.09)
          mesh.setColorAt(i, cur)
          colorDirty = true
        }
      }
    }

    mesh.instanceMatrix.needsUpdate = true
    if (needColorCheck) {
      if (colorDirty && mesh.instanceColor) {
        mesh.instanceColor.needsUpdate = true
      } else {
        colorsSettledRef.current = true
      }
    }
  })

  return (
    <group scale={rigScale}>
      <instancedMesh ref={meshRef} args={[undefined, undefined, beadCount]} frustumCulled={false}>
        <sphereGeometry args={[1, widthSegments, heightSegments]} />
        <meshPhysicalMaterial
          roughness={0.1}
          metalness={0.28}
          clearcoat={1.0}
          clearcoatRoughness={0.05}
          reflectivity={0.96}
        />
      </instancedMesh>
    </group>
  )
}

class CanvasErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false }
  static getDerivedStateFromError() {
    return { hasError: true }
  }
  render() {
    return this.state.hasError ? this.props.fallback : this.props.children
  }
}

export interface OqoBeadCapsuleSceneProps {
  verdict: VerdictMode
  replayKey?: number
  reducedMotion?: boolean
  activeFilter?: boolean
}

export function OqoBeadCapsuleScene({
  verdict,
  replayKey = 0,
  reducedMotion = false,
  activeFilter = false,
}: OqoBeadCapsuleSceneProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const canvasCleanupRef = useRef<(() => void) | null>(null)
  const [contextLost, setContextLost] = useState(false)
  const [isVisible, setIsVisible] = useState(true)
  const [tabVisible, setTabVisible] = useState(() =>
    typeof document !== 'undefined' ? !document.hidden : true
  )
  const [tier, setTier] = useState<QualityTier>(() =>
    getQualityTier(typeof window !== 'undefined' ? window.innerWidth : 1280)
  )

  useEffect(() => {
    const onResize = () => setTier(getQualityTier(window.innerWidth))
    window.addEventListener('resize', onResize, { passive: true })
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Pause rendering when hero is scrolled out of view
  useEffect(() => {
    const el = containerRef.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]) setIsVisible(entries[0].isIntersecting)
      },
      { threshold: 0.05 }
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // Pause rendering when browser tab is hidden
  useEffect(() => {
    const onVisibility = () => setTabVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])

  // Clean up WebGL context listeners on unmount
  useEffect(() => {
    return () => {
      canvasCleanupRef.current?.()
      canvasCleanupRef.current = null
    }
  }, [])

  const fallback = (
    <div className="flex h-full w-full items-center justify-center">
      <img
        src="/assets/oqo-sphere.webp"
        alt="AegisCI verification particle cluster"
        className="aegis-gold-render h-full max-h-[340px] w-auto object-contain opacity-95"
      />
    </div>
  )

  if (contextLost) return fallback

  const shouldAnimate = isVisible && tabVisible

  return (
    <CanvasErrorBoundary fallback={fallback}>
      <div ref={containerRef} className="h-full w-full">
        <Canvas
          frameloop={shouldAnimate ? 'always' : 'demand'}
          camera={{ position: [0, 0, 7.6], fov: 36 }}
          dpr={[1, tier.maxDpr]}
          gl={{
            antialias: true,
            alpha: true,
            powerPreference: 'high-performance',
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: 1.06,
          }}
          onCreated={({ gl }) => {
            canvasCleanupRef.current?.()
            const canvas = gl.domElement
            const onLost = (e: Event) => {
              e.preventDefault()
              setContextLost(true)
            }
            const onRestored = () => setContextLost(false)
            canvas.addEventListener('webglcontextlost', onLost, false)
            canvas.addEventListener('webglcontextrestored', onRestored, false)
            canvasCleanupRef.current = () => {
              canvas.removeEventListener('webglcontextlost', onLost, false)
              canvas.removeEventListener('webglcontextrestored', onRestored, false)
            }
          }}
        >
          <ambientLight intensity={0.44} color="#faf3e3" />
          <hemisphereLight args={['#fffaf0', '#2b200e', 0.94]} />
          <directionalLight position={[-6, 7, 8]} intensity={2.75} color="#fffaf0" />
          <directionalLight position={[7, -3, 5]} intensity={1.35} color="#ebd08f" />
          <pointLight position={[-4.2, 0.4, 3.8]} intensity={1.85} color="#e6c473" />
          <Environment resolution={128} frames={1}>
            <Lightformer
              form="circle"
              intensity={3.2}
              color="#fffcf2"
              position={[-6, 6, 6]}
              scale={6}
            />
            <Lightformer
              form="rect"
              intensity={2.1}
              color="#f3dfae"
              position={[6, 2, 4]}
              scale={[8, 4, 1]}
              target={[0, 0, 0]}
            />
            <Lightformer
              form="ring"
              intensity={1.25}
              color="#a8802c"
              position={[0, -5, 2]}
              rotation={[-Math.PI / 2, 0, 0]}
              scale={10}
            />
          </Environment>
          <BeadSwarm
            verdict={verdict}
            replayKey={replayKey}
            reducedMotion={reducedMotion}
            activeFilter={activeFilter}
            tier={tier}
          />
        </Canvas>
      </div>
    </CanvasErrorBoundary>
  )
}

export default OqoBeadCapsuleScene
