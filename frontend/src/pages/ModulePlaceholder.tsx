import { Badge } from '@/components/ui/Badge'

interface ModulePlaceholderProps {
  title: string
  description: string
  phase: string
}

export function ModulePlaceholder({ title, description, phase }: ModulePlaceholderProps) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">{title}</h1>
          <p className="text-sm text-white/60 mt-1">{description}</p>
        </div>
        <Badge variant="violet">{phase}</Badge>
      </div>

      <div className="border border-dashed border-white/20 bg-[#002125]/70 p-10 sm:p-12 text-center">
        <p className="text-sm text-white font-semibold">
          Module scaffolded and routed.
        </p>
        <p className="text-xs text-white/55 mt-2 max-w-md mx-auto leading-relaxed">
          Interactive backend-backed workflows for {title} are not yet connected and will be
          implemented in {phase} while preserving the AegisCI design system.
        </p>
      </div>
    </div>
  )
}
