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
          'inline-flex items-center justify-center gap-2 rounded-lg font-medium tracking-[-0.005em] transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2f94a0]/70 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0c]',
          {
            'bg-[#f2f4f5] text-[#090b0c] hover:bg-white shadow-[0_1px_2px_rgba(0,0,0,0.3)] active:scale-[0.985]':
              variant === 'primary',
            'bg-[#15191c] text-[#e4e7e9] border border-white/[0.1] hover:border-white/[0.2] hover:bg-[#1b2024]':
              variant === 'secondary',
            'text-[#9ca3a8] hover:text-white hover:bg-white/[0.05]':
              variant === 'ghost',
            'bg-[#e05d5d]/12 text-[#f09b9b] border border-[#e05d5d]/25 hover:bg-[#e05d5d]/20':
              variant === 'danger',
          },
          {
            'h-8 px-3 text-xs': size === 'sm',
            'h-9 px-4 text-[13px]': size === 'md',
            'h-11 px-5 text-sm': size === 'lg',
          },
          className
        )}
        {...props}
      />
    )
  }
)
Button.displayName = 'Button'
