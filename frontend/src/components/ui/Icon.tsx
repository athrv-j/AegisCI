import type { LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

interface IconProps {
  icon: LucideIcon
  size?: 'xs' | 'sm' | 'md' | 'lg'
  tone?: 'default' | 'blue' | 'violet' | 'emerald' | 'rose' | 'amber' | 'muted'
  className?: string
}

export function Icon({
  icon: LucideComponent,
  size = 'md',
  tone = 'default',
  className,
}: IconProps) {
  return (
    <LucideComponent
      className={cn(
        'shrink-0',
        {
          'h-3.5 w-3.5': size === 'xs',
          'h-4 w-4': size === 'sm',
          'h-5 w-5': size === 'md',
          'h-6 w-6': size === 'lg',
        },
        {
          'text-slate-100': tone === 'default',
          'text-blue-400': tone === 'blue',
          'text-violet-400': tone === 'violet',
          'text-emerald-400': tone === 'emerald',
          'text-rose-400': tone === 'rose',
          'text-amber-400': tone === 'amber',
          'text-slate-400': tone === 'muted',
        },
        className
      )}
      aria-hidden="true"
    />
  )
}
