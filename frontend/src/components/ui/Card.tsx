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
        'rounded-2xl transition-[border-color,box-shadow] duration-200',
        {
          'bg-white border border-[#0a0d0e]/[0.08] shadow-[0_1px_2px_rgba(10,13,14,0.04),0_8px_24px_-16px_rgba(10,13,14,0.08)] hover:border-[#0a0d0e]/[0.14]':
            variant === 'default',
          'bg-white border border-[#0a0d0e]/[0.1] shadow-[0_12px_36px_-12px_rgba(10,13,14,0.14)]':
            variant === 'elevated',
          'bg-white/80 backdrop-blur-md border border-[#0a0d0e]/[0.08]':
            variant === 'glass',
          'bg-transparent border border-[#0a0d0e]/[0.1] hover:border-[#1b7f8e]/45':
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
