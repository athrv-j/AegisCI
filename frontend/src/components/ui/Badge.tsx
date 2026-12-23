import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface BadgeProps {
  children: ReactNode
  variant?: 'verified' | 'blocked' | 'review' | 'neutral' | 'violet'
  className?: string
}

const DOT_COLOR = {
  verified: 'bg-[#4dbd8c]',
  blocked: 'bg-[#d96c6c]',
  review: 'bg-[#d9a04e]',
  neutral: 'bg-[#8f8e88]',
  violet: 'bg-[#4ba8b0]',
}

export function Badge({ children, variant = 'neutral', className }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize tracking-[-0.005em] border',
        {
          'bg-[#4dbd8c]/10 text-[#86d9b4] border-[#4dbd8c]/24': variant === 'verified',
          'bg-[#d96c6c]/10 text-[#eba0a0] border-[#d96c6c]/24': variant === 'blocked',
          'bg-[#d9a04e]/10 text-[#ecc383] border-[#d9a04e]/26': variant === 'review',
          'bg-[#f3efe7]/[0.045] text-[#c2beb5] border-[#f3efe7]/[0.1]': variant === 'neutral',
          'bg-[#4ba8b0]/12 text-[#8ccfd4] border-[#4ba8b0]/28': variant === 'violet',
        },
        className
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', DOT_COLOR[variant])} aria-hidden="true" />
      {children}
    </span>
  )
}
