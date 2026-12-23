import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, Loader2, ArrowLeft, ShieldCheck } from 'lucide-react'
import { motion, useReducedMotion } from 'framer-motion'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { ApiError } from '@/lib/api'
import { AEGIS_EASE } from '@/lib/motion'

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const prefersReducedMotion = useReducedMotion()
  const redirectTo = (location.state as { from?: string } | null)?.from || '/app'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (!email.trim() || !password) {
      setError('Enter both your email address and password.')
      return
    }
    setSubmitting(true)
    try {
      await login(email.trim(), password)
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : 'Unable to sign in. Please try again.'
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="aegis-ivory-console min-h-screen w-full flex flex-col justify-between px-6 py-8">
      <header className="mx-auto w-full max-w-6xl flex items-center justify-between border-b border-[#b89244]/18 pb-5">
        <Link
          to="/"
          className="focus:outline-none [&_span>span]:text-[#a37b2d] [&_svg_circle]:fill-[#b89244]"
        >
          <AegisLogo tone="light" />
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 rounded-full border border-[#b89244]/24 bg-white/80 px-3.5 py-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#5b5346] hover:border-[#b89244]/48 hover:text-[#181611] hover:bg-white transition-all"
        >
          <ArrowLeft className="h-3.5 w-3.5 text-[#8a641b]" />
          Back
        </Link>
      </header>

      <main className="mx-auto w-full max-w-[440px] py-12">
        <motion.div
          initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, ease: AEGIS_EASE }}
          className="relative overflow-hidden rounded-2xl border border-[#b89244]/26 bg-gradient-to-b from-white to-[#fcfaf5] p-8 sm:p-9 shadow-[inset_0_1px_0_rgba(255,255,255,0.95),0_2px_6px_rgba(24,20,14,0.04),0_20px_48px_rgba(140,108,42,0.1)] space-y-6"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r from-transparent via-[#c9a456]/80 to-transparent"
          />

          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-[#b89244]/28 bg-[#faf5ea] px-2.5 py-1 text-[10px] font-mono font-medium uppercase tracking-[0.18em] text-[#8a641b] mb-3.5">
              <ShieldCheck className="h-3 w-3 text-[#b08834]" />
              Workspace Access
            </div>
            <h1 className="text-[28px] font-bold tracking-[-0.03em] text-[#14120e] leading-tight">
              Sign in to AegisCI
            </h1>
            <p className="text-[13px] text-[#625a4c] mt-2 leading-relaxed">
              Authenticate to access your protected workspaces and runtime security console.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label
                htmlFor="login-email"
                className="block text-[10.5px] font-mono font-medium uppercase tracking-[0.14em] text-[#5b5346]"
              >
                Email Address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="w-full rounded-lg border border-[#b89244]/28 bg-white px-3.5 py-2.5 text-sm text-[#181611] placeholder:text-[#8f8778] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="login-password"
                className="block text-[10.5px] font-mono font-medium uppercase tracking-[0.14em] text-[#5b5346]"
              >
                Password
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                className="w-full rounded-lg border border-[#b89244]/28 bg-white px-3.5 py-2.5 text-sm text-[#181611] placeholder:text-[#8f8778] focus:outline-none"
              />
            </div>

            {error && (
              <div
                role="alert"
                className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-3.5 py-2.5 text-xs text-[#f3a6a6]"
              >
                {error}
              </div>
            )}

            <div className="pt-1">
              <Button type="submit" size="lg" className="w-full rounded-lg font-semibold" disabled={submitting}>
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <>
                    Sign In
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </Button>
            </div>
          </form>

          <div className="pt-4 border-t border-[#b89244]/16 text-[13px] text-[#6a6254] flex items-center justify-between">
            <span>Need a workspace?</span>
            <Link
              to="/register"
              className="font-semibold text-[#8a641b] hover:text-[#181611] transition-colors"
            >
              Create account →
            </Link>
          </div>
        </motion.div>
      </main>

      <footer className="mx-auto w-full max-w-6xl border-t border-[#b89244]/16 pt-5 text-[10.5px] font-medium uppercase tracking-[0.14em] text-[#756c5c] flex flex-wrap gap-2 items-center justify-between">
        <span>Trust the Developer. Verify the Agent.</span>
        <span>Argon2id · JWT · PostgreSQL RLS</span>
      </footer>
    </div>
  )
}
