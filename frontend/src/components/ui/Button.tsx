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
          'inline-flex items-center justify-center gap-2 rounded-[10px] font-medium tracking-[-0.005em] transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-[#1b7f8e]/50 focus-visible:ring-offset-2 focus-visible:ring-offset-[#f3f4f6]',
          {
            'aegis-dark-pill bg-[#002125] text-white hover:bg-[#0a363c] shadow-[0_1px_2px_rgba(0,33,37,0.2)] active:scale-[0.985]':
              variant === 'primary',
            'bg-white text-[#0b0f12] border border-[#0a0d0e]/[0.13] hover:bg-[#f7f8fa] hover:border-[#0a0d0e]/[0.22] shadow-[0_1px_2px_rgba(10,13,14,0.04)]':
              variant === 'secondary',
            'text-[#4b5659] hover:text-[#0b0f12] hover:bg-[#0a0d0e]/[0.05]':
              variant === 'ghost',
            'bg-[#fef3f2] text-[#b42318] border border-[#fecdca] hover:bg-[#fee4e2]':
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
