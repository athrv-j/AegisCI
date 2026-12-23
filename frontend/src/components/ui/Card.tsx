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
        'transition-colors duration-200',
        {
          'bg-[#002125] border border-white/10': variant === 'default',
          'bg-[#073136] border border-white/15 shadow-[0_18px_48px_rgba(0,0,0,0.35)]':
            variant === 'elevated',
          'surface-glass': variant === 'glass',
          'bg-transparent border border-white/12 hover:border-[#68cad4]/45':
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
