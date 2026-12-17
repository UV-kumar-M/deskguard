import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { login } from '../api/auth'
import { setToken } from '../api/client'
import type { User } from '../types'
import { ErrorBanner } from '../components/ErrorBanner'

type Props = {
  onLogin: (user: User) => void
}

const DEMO_USERS = [
  { label: 'Alice (Employee)', email: 'alice@deskguard.demo' },
  { label: 'Bob (Employee)', email: 'bob@deskguard.demo' },
  { label: 'Admin (IT Agent)', email: 'admin@deskguard.demo' },
]

export function LoginPage({ onLogin }: Props) {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const showDemoHints = import.meta.env.VITE_SHOW_DEMO_HINTS === 'true'
  const demoPassword = import.meta.env.VITE_DEMO_PASSWORD ?? ''

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!email.trim() || !password) {
      setError(new Error('Email and password are required.'))
      return
    }
    setSubmitting(true)
    try {
      const res = await login(email.trim(), password)
      setToken(res.access_token)
      onLogin(res.user)
      navigate(res.user.role === 'it_agent' ? '/admin' : '/employee', { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setSubmitting(false)
    }
  }

  const fillDemo = (demoEmail: string) => {
    setEmail(demoEmail)
    if (demoPassword) setPassword(demoPassword)
    setError(null)
  }

  return (
    <main className="login-page">
      <div className="login-shell">
        <div className="login-brand">
          <div className="wordmark" aria-label="DeskGuard">
            <span className="wordmark-mark" aria-hidden="true">DG</span>
            <span className="wordmark-name">DeskGuard</span>
          </div>
          <p className="login-tagline">Internal IT helpdesk & access assistant</p>
        </div>

        <section className="login-card" aria-label="Sign in">
          <div className="login-card-header">
            <h1>Sign in</h1>
            <p className="muted">Use your DeskGuard account to continue.</p>
          </div>

          {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Sign-in failed" /> : null}

          <form className="form" onSubmit={(e) => void handleSubmit(e)} noValidate>
            <div className="field">
              <label className="field-label" htmlFor="email">Email</label>
              <input
                id="email"
                name="email"
                type="email"
                className="input"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@deskguard.demo"
                disabled={submitting}
                required
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="password">Password</label>
              <input
                id="password"
                name="password"
                type="password"
                className="input"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                disabled={submitting}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? 'Signing in...' : 'Sign in'}
            </button>
          </form>

          {showDemoHints && (
            <div className="demo-hints" aria-label="Demo accounts">
              <p className="demo-hints-label">Demo personas</p>
              <div className="demo-hints-buttons">
                {DEMO_USERS.map((u) => (
                  <button
                    key={u.email}
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => fillDemo(u.email)}
                    disabled={submitting}
                  >
                    {u.label}
                  </button>
                ))}
              </div>
              <p className="muted small demo-hints-note">
                Quick-fill uses configured demo credentials only when <code>VITE_SHOW_DEMO_HINTS</code> is enabled.
              </p>
            </div>
          )}
        </section>

        <p className="login-footer muted small">Authorized access only. Activity may be logged.</p>
      </div>
    </main>
  )
}
