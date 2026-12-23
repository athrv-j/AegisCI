import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Loader2, ArrowLeft } from 'lucide-react'
import { AegisLogo } from '@/components/brand/AegisLogo'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/context/AuthContext'
import { ApiError } from '@/lib/api'

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [workspaceName, setWorkspaceName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (fullName.trim().length < 2) {
      setError('Full name must be at least 2 characters.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.')
      return
    }
    setSubmitting(true)
    try {
      await register({
        fullName: fullName.trim(),
        email: email.trim(),
        password,
        workspaceName: workspaceName.trim() || undefined,
      })
      navigate('/app', { replace: true })
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : 'Unable to complete registration. Please try again.'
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
              New Account
            </div>
            <h1 className="text-3xl font-bold tracking-[-0.03em] text-white">
              Create your workspace
            </h1>
            <p className="text-xs text-white/60 mt-2">
              Your account is assigned as <span className="text-white">OWNER</span> of an isolated
              Neon PostgreSQL workspace.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <label
                htmlFor="reg-name"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
              >
                Full Name
              </label>
              <input
                id="reg-name"
                type="text"
                autoComplete="name"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Jane Doe"
                className="w-full border border-white/15 bg-[#00171a] px-3.5 py-2.5 text-sm text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="reg-email"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
              >
                Work Email
              </label>
              <input
                id="reg-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="jane@company.com"
                className="w-full border border-white/15 bg-[#00171a] px-3.5 py-2.5 text-sm text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="reg-workspace"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
              >
                Workspace Name (optional)
              </label>
              <input
                id="reg-workspace"
                type="text"
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
                placeholder="Acme Engineering"
                className="w-full border border-white/15 bg-[#00171a] px-3.5 py-2.5 text-sm text-white placeholder:text-white/30 focus:border-[#68cad4] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="reg-password"
                className="block text-[10.5px] font-mono uppercase tracking-[0.14em] text-white/65"
              >
                Password (min 8 chars)
              </label>
              <input
                id="reg-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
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
                  Create Account
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </Button>
          </form>

          <div className="pt-4 border-t border-white/10 text-xs text-white/55 flex items-center justify-between">
            <span>Already have an account?</span>
            <Link
              to="/login"
              className="font-semibold text-[#7ce3ec] hover:text-white transition-colors"
            >
              Sign in →
            </Link>
          </div>
        </div>
      </main>

      <footer className="mx-auto w-full max-w-6xl border-t border-white/10 pt-5 text-[10px] uppercase tracking-[0.14em] text-white/40 flex items-center justify-between">
        <span>Trust the Developer. Verify the Agent.</span>
        <span>Multi-Tenant Neon PostgreSQL</span>
      </footer>
    </div>
  )
}
