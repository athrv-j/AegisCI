import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Button } from '@/components/ui/Button'
import { Container } from '@/components/ui/Container'

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-white/10 bg-[#00171a]/88 backdrop-blur-md">
      <Container className="flex h-16 items-center justify-between">
        <Link to="/" className="focus:outline-none">
          <AegisLogo tone="dark" />
        </Link>

        <nav className="hidden md:flex items-center gap-8 text-xs font-semibold uppercase tracking-[0.14em] text-white/65">
          <Link to="/" className="hover:text-white transition-colors">
            Home
          </Link>
          <Link to="/design-system" className="hover:text-white transition-colors">
            Design System
          </Link>
          <Link to="/app" className="hover:text-white transition-colors">
            Console
          </Link>
        </nav>

        <div className="flex items-center gap-3">
          <Link to="/app">
            <Button size="sm">
              Launch Console
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
        </div>
      </Container>
    </header>
  )
}
