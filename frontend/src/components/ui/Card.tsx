import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  variant?: 'default' | 'elevated' | 'glass' | 'bordered'
  padding?: 'none' | 'sm' | 'md' | 'lg'
}

export function Card({
  className,
  variant = 'default',
  padding = 'md',
  ...props
}: CardProps) {
  return (
    <div
      className={cn(
        'rounded-xl transition-[border-color,background-color,box-shadow] duration-200',
        {
          'bg-[#0f1214] border border-white/[0.07] shadow-[inset_0_1px_0_rgba(255,255,255,0.035)] hover:border-white/[0.13]':
            variant === 'default',
          'bg-[#15191c] border border-white/[0.11] shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_18px_48px_rgba(0,0,0,0.42)]':
            variant === 'elevated',
          'bg-[#0f1214]/80 backdrop-blur-xl border border-white/[0.08] hover:border-white/[0.14]':
            variant === 'glass',
          'bg-transparent border border-white/[0.09] hover:border-white/[0.18]':
            variant === 'bordered',
        },
        {
          'p-0': padding === 'none',
          'p-4': padding === 'sm',
          'p-6': padding === 'md',
          'p-8': padding === 'lg',
        },
        className
      )}
      {...props}
    />
  )
}
