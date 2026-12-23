import { cn } from '@/lib/utils'

interface AegisLogoProps {
  className?: string
  showText?: boolean
  tone?: 'dark' | 'light'
  wordmarkOnly?: boolean
}

export function AegisLogo({
  className,
  showText = true,
  tone = 'light',
  wordmarkOnly = false,
}: AegisLogoProps) {
  const isDarkSurface = tone === 'dark'

  return (
    <div className={cn('inline-flex items-center gap-2 select-none', className)}>
      {!wordmarkOnly && (
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="shrink-0"
          aria-hidden="true"
        >
          <path
            d="M4 5L11.5 12L4 19H8.6L16 12L8.6 5H4Z"
            fill={isDarkSurface ? '#dfc07a' : '#14120e'}
          />
          <circle
            cx="19"
            cy="12"
            r="2.4"
            fill={isDarkSurface ? '#FFFFFF' : '#b08834'}
          />
        </svg>
      )}
      {showText && (
        <span
          className={cn(
            'text-[15px] font-extrabold tracking-[0.14em] uppercase',
            isDarkSurface ? 'text-white' : 'text-[#050707]'
          )}
        >
          AEGIS
          <span className={isDarkSurface ? 'text-[#dfc07a]' : 'text-[#a37b2d]'}>
            CI
          </span>
        </span>
      )}
    </div>
  )
}
