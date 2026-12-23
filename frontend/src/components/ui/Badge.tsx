import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface BadgeProps {
  children: ReactNode
  variant?: 'verified' | 'blocked' | 'review' | 'neutral' | 'violet'
  className?: string
}

export function Badge({ children, variant = 'neutral', className }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 px-2.5 py-0.5 text-[10px] font-bold tracking-[0.12em] uppercase border',
        {
          'bg-[#0f7d72]/20 text-[#7be0d3] border-[#25a898]/40': variant === 'verified',
          'bg-[#b83232]/20 text-[#f3a6a6] border-[#d44c4c]/40': variant === 'blocked',
          'bg-[#c4861e]/20 text-[#f3cf88] border-[#e0a83e]/40': variant === 'review',
          'bg-white/[0.05] text-white/70 border-white/15': variant === 'neutral',
          'bg-[#2f94a0]/20 text-[#87cad1] border-[#55b0ba]/40': variant === 'violet',
        },
        className
      )}
    >
      {children}
    </span>
  )
}
