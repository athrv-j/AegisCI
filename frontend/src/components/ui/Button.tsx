import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md' | 'lg'
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'primary', size = 'md', ...props }, ref) => {
    return (
      <button
        ref={ref}
        className={cn(
          'inline-flex items-center justify-center gap-2 font-semibold tracking-[0.06em] uppercase transition-all duration-200 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-[#55b0ba] focus-visible:ring-offset-2 focus-visible:ring-offset-[#00171a]',
          {
            'bg-[#2f94a0] text-white hover:bg-[#3ca8b5] active:scale-[0.99]':
              variant === 'primary',
            'bg-[#073136] text-white border border-white/15 hover:border-[#68cad4]/60 hover:bg-[#0b3f45]':
              variant === 'secondary',
            'text-white/75 hover:text-white hover:bg-white/[0.06]':
              variant === 'ghost',
            'bg-[#b83232]/20 text-[#f3a6a6] border border-[#b83232]/40 hover:bg-[#b83232]/35':
              variant === 'danger',
          },
          {
            'h-8 px-3 text-[11px]': size === 'sm',
            'h-10 px-4 text-xs': size === 'md',
            'h-12 px-6 text-xs': size === 'lg',
          },
          className
        )}
        {...props}
      />
    )
  }
)
Button.displayName = 'Button'
