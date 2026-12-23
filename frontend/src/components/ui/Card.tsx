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
          'oqo-card-surface border border-[#f3efe7]/[0.075] hover:border-[#f3efe7]/[0.14]':
            variant === 'default',
          'bg-[#191c22] border border-[#f3efe7]/[0.12] shadow-[inset_0_1px_0_rgba(243,239,231,0.07),0_18px_48px_rgba(0,0,0,0.44)]':
            variant === 'elevated',
          'bg-[#131519]/80 backdrop-blur-xl border border-[#f3efe7]/[0.08] hover:border-[#4ba8b0]/30':
            variant === 'glass',
          'bg-transparent border border-[#f3efe7]/[0.09] hover:border-[#d49a6a]/40':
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
