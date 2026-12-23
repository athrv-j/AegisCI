import { useRef, useMemo } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Float, Sparkles } from '@react-three/drei'
import * as THREE from 'three'

export type VerdictMode = 'allow' | 'deny' | 'escalate'

const VERDICT_COLORS: Record<VerdictMode, { main: string; emissive: string }> = {
  allow: { main: '#10b981', emissive: '#059669' },
  deny: { main: '#f43f5e', emissive: '#e11d48' },
  escalate: { main: '#f59e0b', emissive: '#d97706' },
}

interface GatewayCoreProps {
  verdict: VerdictMode
  reducedMotion: boolean
}

function GatewayCore({ verdict, reducedMotion }: GatewayCoreProps) {
  const outerRingRef = useRef<THREE.Mesh>(null)
  const midRingRef = useRef<THREE.Mesh>(null)
  const innerRingRef = useRef<THREE.Mesh>(null)
  const coreRef = useRef<THREE.Mesh>(null)
  const packetRef = useRef<THREE.Mesh>(null)
  const progressRef = useRef(0)

  const targetColor = useMemo(() => new THREE.Color(VERDICT_COLORS[verdict].main), [verdict])
  const targetEmissive = useMemo(
    () => new THREE.Color(VERDICT_COLORS[verdict].emissive),
    [verdict]
  )

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05)
    const speed = reducedMotion ? 0.15 : 1

    // Subtle pointer parallax on the whole rig
    const { x, y } = state.pointer
    state.camera.position.x = THREE.MathUtils.lerp(state.camera.position.x, x * 0.65, 0.04)
    state.camera.position.y = THREE.MathUtils.lerp(state.camera.position.y, y * 0.4, 0.04)
    state.camera.lookAt(0, 0, 0)

    if (outerRingRef.current) {
      outerRingRef.current.rotation.z += dt * 0.18 * speed
      outerRingRef.current.rotation.x = Math.PI * 0.12 + Math.sin(state.clock.elapsedTime * 0.3) * 0.08
    }
    if (midRingRef.current) {
      midRingRef.current.rotation.y -= dt * 0.42 * speed
      midRingRef.current.rotation.x = Math.PI * 0.38
    }
    if (innerRingRef.current) {
      innerRingRef.current.rotation.z -= dt * 0.65 * speed
      innerRingRef.current.rotation.y += dt * 0.3 * speed
    }

    if (coreRef.current) {
      coreRef.current.rotation.y += dt * 0.32 * speed
      coreRef.current.rotation.x += dt * 0.16 * speed
      const mat = coreRef.current.material as THREE.MeshStandardMaterial
      mat.color.lerp(targetColor, 0.06)
      mat.emissive.lerp(targetEmissive, 0.06)
    }

    // Proposed action packet traveling: Agent (-3.4) -> Gateway (0) -> Verdict (+3.4)
    if (packetRef.current && !reducedMotion) {
      progressRef.current = (progressRef.current + dt * 0.28) % 1
      const t = progressRef.current
      let px = 0
      let py = 0
      let scale = 1

      if (t < 0.42) {
        // Approaching the gateway
        const u = t / 0.42
        px = THREE.MathUtils.lerp(-3.5, 0, u)
        py = Math.sin(u * Math.PI) * 0.35
      } else if (t < 0.58) {
        // Inside the gateway being verified
        px = 0
        py = 0
        scale = 1 + Math.sin(((t - 0.42) / 0.16) * Math.PI) * 0.55
      } else {
        // Exiting toward verdict destination
        const u = (t - 0.58) / 0.42
        px = THREE.MathUtils.lerp(0, 3.5, u)
        if (verdict === 'allow') py = THREE.MathUtils.lerp(0, 0.6, u)
        else if (verdict === 'deny') py = THREE.MathUtils.lerp(0, -0.75, u)
        else py = THREE.MathUtils.lerp(0, 0.05, u)
      }

      packetRef.current.position.set(px, py, 0.2)
      packetRef.current.scale.setScalar(scale)
      const pMat = packetRef.current.material as THREE.MeshStandardMaterial
      pMat.color.lerp(t < 0.5 ? new THREE.Color('#60a5fa') : targetColor, 0.12)
      pMat.emissive.lerp(t < 0.5 ? new THREE.Color('#2563eb') : targetEmissive, 0.12)
    }
  })

  return (
    <group>
      {/* Subtle architectural beam paths */}
      <mesh rotation={[0, 0, Math.PI / 2]} position={[-1.8, 0, -0.2]}>
        <cylinderGeometry args={[0.012, 0.012, 3.2, 8]} />
        <meshBasicMaterial color="#3b82f6" transparent opacity={0.28} />
      </mesh>
      <mesh rotation={[0, 0, Math.PI / 2]} position={[1.8, 0, -0.2]}>
        <cylinderGeometry args={[0.012, 0.012, 3.2, 8]} />
        <meshBasicMaterial color={VERDICT_COLORS[verdict].main} transparent opacity={0.3} />
      </mesh>

      {/* Outer precision verification ring */}
      <mesh ref={outerRingRef}>
        <torusGeometry args={[2.05, 0.028, 16, 128]} />
        <meshStandardMaterial
          color="#1e293b"
          metalness={0.9}
          roughness={0.18}
          emissive="#1d4ed8"
          emissiveIntensity={0.35}
        />
      </mesh>

      {/* Mid tilted orbital ring */}
      <mesh ref={midRingRef}>
        <torusGeometry args={[1.55, 0.022, 16, 96]} />
        <meshStandardMaterial
          color="#3b82f6"
          metalness={0.8}
          roughness={0.22}
          emissive="#2563eb"
          emissiveIntensity={0.55}
        />
      </mesh>

      {/* Inner violet-accent ring */}
      <mesh ref={innerRingRef}>
        <torusGeometry args={[1.1, 0.016, 16, 80]} />
        <meshStandardMaterial
          color="#7c3aed"
          metalness={0.75}
          roughness={0.2}
          emissive="#6d28d9"
          emissiveIntensity={0.6}
        />
      </mesh>

      {/* Central Verification Crystal Core */}
      <Float speed={reducedMotion ? 0 : 1.4} rotationIntensity={0.15} floatIntensity={0.2}>
        <mesh ref={coreRef}>
          <octahedronGeometry args={[0.62, 0]} />
          <meshStandardMaterial
            color={VERDICT_COLORS[verdict].main}
            metalness={0.65}
            roughness={0.15}
            emissive={VERDICT_COLORS[verdict].emissive}
            emissiveIntensity={0.85}
          />
        </mesh>
      </Float>

      {/* Animated Proposed Action Packet */}
      <mesh ref={packetRef} position={[-2.2, 0, 0.2]}>
        <icosahedronGeometry args={[0.14, 1]} />
        <meshStandardMaterial
          color="#60a5fa"
          emissive="#2563eb"
          emissiveIntensity={1.6}
          roughness={0.1}
        />
      </mesh>

      {/* Restrained atmospheric depth particles */}
      {!reducedMotion && (
        <Sparkles
          count={38}
          scale={[7, 4.5, 4]}
          size={1.2}
          speed={0.25}
          opacity={0.35}
          color="#60a5fa"
        />
      )}
    </group>
  )
}

export function SecurityGatewayScene({
  verdict,
  reducedMotion = false,
}: {
  verdict: VerdictMode
  reducedMotion?: boolean
}) {
  return (
    <div className="relative h-full w-full">
      <Canvas
        camera={{ position: [0, 0, 6.2], fov: 42 }}
        dpr={[1, 1.5]}
        gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
      >
        <ambientLight intensity={0.45} />
        <directionalLight position={[5, 6, 5]} intensity={1.8} color="#93c5fd" />
        <pointLight position={[-4, -2, 3]} intensity={1.2} color="#7c3aed" />
        <pointLight position={[4, 1, 2]} intensity={1.0} color={VERDICT_COLORS[verdict].main} />
        <GatewayCore verdict={verdict} reducedMotion={reducedMotion} />
      </Canvas>
    </div>
  )
}
export default SecurityGatewayScene
