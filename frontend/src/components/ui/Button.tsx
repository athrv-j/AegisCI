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
          'inline-flex items-center justify-center gap-2 rounded-lg font-medium tracking-[-0.005em] transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-[#4ba8b0]/70 focus-visible:ring-offset-2 focus-visible:ring-offset-[#0b0c0e]',
          {
            'bg-[#f3efe7] text-[#111317] hover:bg-[#faf7f0] shadow-[0_1px_2px_rgba(0,0,0,0.3)] active:scale-[0.985]':
              variant === 'primary',
            'bg-[#191c22] text-[#e9e4da] border border-[#f3efe7]/[0.11] hover:border-[#d49a6a]/45 hover:bg-[#20242c]':
              variant === 'secondary',
            'text-[#9c9b97] hover:text-[#f3efe7] hover:bg-[#f3efe7]/[0.05]':
              variant === 'ghost',
            'bg-[#d96c6c]/12 text-[#eba0a0] border border-[#d96c6c]/26 hover:bg-[#d96c6c]/20':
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
