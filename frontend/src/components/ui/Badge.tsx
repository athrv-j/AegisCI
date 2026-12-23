import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface BadgeProps {
  children: ReactNode
  variant?: 'verified' | 'blocked' | 'review' | 'neutral' | 'violet'
  className?: string
}

const DOT_COLOR = {
  verified: 'bg-[#0d8a5a]',
  blocked: 'bg-[#c9342c]',
  review: 'bg-[#d97706]',
  neutral: 'bg-[#6c7680]',
  violet: 'bg-[#1b7f8e]',
}

export function Badge({ children, variant = 'neutral', className }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize tracking-[-0.005em] border',
        {
          'bg-[#ecfdf3] text-[#067647] border-[#abefc6]': variant === 'verified',
          'bg-[#fef3f2] text-[#b42318] border-[#fecdca]': variant === 'blocked',
          'bg-[#fffaeb] text-[#b54708] border-[#fedf89]': variant === 'review',
          'bg-[#f2f4f7] text-[#344054] border-[#e2e6ec]': variant === 'neutral',
          'bg-[#eef8f9] text-[#0e606c] border-[#b8e3e8]': variant === 'violet',
        },
        className
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', DOT_COLOR[variant])} aria-hidden="true" />
      {children}
    </span>
  )
}
