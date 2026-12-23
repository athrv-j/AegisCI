import { ShieldAlert } from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Container } from '@/components/ui/Container'

export function Footer() {
  return (
    <footer className="border-t border-white/10 bg-[#002125] py-10">
      <Container className="flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-white/55">
        <div className="flex items-center gap-3">
          <AegisLogo tone="dark" />
          <span className="hidden sm:inline text-white/25">|</span>
          <span>Trust the Developer. Verify the Agent.</span>
        </div>
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-3.5 w-3.5 text-[#7ce3ec]" />
          <span>AegisCI · Runtime Security for AI Agents</span>
        </div>
      </Container>
    </footer>
  )
}
