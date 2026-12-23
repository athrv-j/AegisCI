import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, Loader2, ArrowLeft } from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { ApiError } from '@/lib/api'

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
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
    <div className="min-h-screen w-full bg-[#00171a] text-white flex flex-col justify-between px-6 py-8">
      <div className="mx-auto w-full max-w-6xl flex items-center justify-between border-b border-white/10 pb-5">
        <Link to="/" className="focus:outline-none">
          <AegisLogo tone="dark" />
        </Link>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-white/60 hover:text-white transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back
        </Link>
      </div>

      <main className="mx-auto w-full max-w-md py-12">
        <div className="border border-white/12 bg-[#002125] p-8 space-y-6">
          <div>
            <div className="text-[10px] font-mono uppercase tracking-[0.2em] text-[#7ce3ec] mb-2">
              Workspace Access
            </div>
            <h1 className="text-3xl font-bold tracking-[-0.03em] text-white">
              Sign in to AegisCI
            </h1>
            <p className="text-xs text-white/60 mt-2">
              Authenticate to access your protected workspaces and runtime console.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label
                htmlFor="login-email"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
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
                className="w-full border border-white/15 bg-[#00171a] px-3.5 py-2.5 text-sm text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="login-password"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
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
                className="w-full border border-white/15 bg-[#00171a] px-3.5 py-2.5 text-sm text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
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

            <Button type="submit" size="lg" className="w-full" disabled={submitting}>
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <>
                  Sign In
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </Button>
          </form>

          <div className="pt-4 border-t border-white/10 text-xs text-white/55 flex items-center justify-between">
            <span>Need a workspace?</span>
            <Link
              to="/register"
              className="font-semibold text-[#7ce3ec] hover:text-white transition-colors"
            >
              Create account →
            </Link>
          </div>
        </div>
      </main>

      <footer className="mx-auto w-full max-w-6xl border-t border-white/10 pt-5 text-[10px] uppercase tracking-[0.14em] text-white/40 flex items-center justify-between">
        <span>Trust the Developer. Verify the Agent.</span>
        <span>Argon2id · JWT · PostgreSQL RLS</span>
      </footer>
    </div>
  )
}
