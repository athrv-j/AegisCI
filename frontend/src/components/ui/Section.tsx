import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

interface SectionProps extends HTMLAttributes<HTMLElement> {
  spacing?: 'sm' | 'md' | 'lg'
  bordered?: boolean
}

export function Section({
  className,
  spacing = 'md',
  bordered = false,
  ...props
}: SectionProps) {
  return (
    <section
      className={cn(
        bordered && 'border-t border-slate-800/70',
        {
          'py-12 lg:py-16': spacing === 'sm',
          'py-16 lg:py-24': spacing === 'md',
          'py-24 lg:py-32': spacing === 'lg',
        },
        className
      )}
      {...props}
    />
  )
}
