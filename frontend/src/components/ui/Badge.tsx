import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface BadgeProps {
  children: ReactNode
  variant?: 'verified' | 'blocked' | 'review' | 'neutral' | 'violet'
  className?: string
}

const DOT_COLOR = {
  verified: 'bg-[#2fb37c]',
  blocked: 'bg-[#e05d5d]',
  review: 'bg-[#e0a63b]',
  neutral: 'bg-[#8a939a]',
  violet: 'bg-[#68cad4]',
}

export function Badge({ children, variant = 'neutral', className }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize tracking-[-0.005em] border',
        {
          'bg-[#2fb37c]/10 text-[#72d9ad] border-[#2fb37c]/22': variant === 'verified',
          'bg-[#e05d5d]/10 text-[#f09b9b] border-[#e05d5d]/22': variant === 'blocked',
          'bg-[#e0a63b]/10 text-[#f2cb7e] border-[#e0a63b]/22': variant === 'review',
          'bg-white/[0.04] text-[#b4bcc2] border-white/[0.09]': variant === 'neutral',
          'bg-[#2f94a0]/12 text-[#87cad1] border-[#2f94a0]/28': variant === 'violet',
        },
        className
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full shrink-0', DOT_COLOR[variant])} aria-hidden="true" />
      {children}
    </span>
  )
}
