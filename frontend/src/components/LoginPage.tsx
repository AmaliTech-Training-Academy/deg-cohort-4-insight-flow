import { useState } from 'react'
import type { FormEvent } from 'react'
import { login, InvalidCredentialsError } from '../api'
import Aurora from './Aurora'
import Logo from './Logo'

type LoginPageProps = {
  onLoginSuccess: () => void
}

// A card with two halves: the colour cloud with what InsightFlow does, and the sign-in form.
function LoginPage({ onLoginSuccess }: LoginPageProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  // True when the server said the email and password don't match,
  // so both fields get a red border.
  const [wrongDetails, setWrongDetails] = useState(false)
  const [loading, setLoading] = useState(false)

  async function handleSubmit(event: FormEvent) {
    // Stop the browser from reloading the page (its default for forms).
    event.preventDefault()
    setError('')
    setWrongDetails(false)
    setLoading(true)

    try {
      await login(email, password)
      onLoginSuccess()
    } catch (err) {
      setWrongDetails(err instanceof InvalidCredentialsError)
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      {/* One card in the middle of the screen that holds both halves. */}
      <div className="login-card">
        <section className="login-panel">
          <Aurora variant="panel" />
          <Logo />
          <div>
            <p className="login-tagline">Sales, ratings and stock, in one place.</p>
            <p className="login-pitch">
              Upload your files, run the pipeline and see what changed across every region.
            </p>
          </div>
          <p className="login-help">Trouble signing in? Ask your InsightFlow admin.</p>
        </section>

        <main className="login-main">
          <div className="login-box">
            <h1 className="page-title">Sign in</h1>
            <p className="login-intro">Use your work email to see the dashboard.</p>

            <form className="login-form" onSubmit={handleSubmit}>
              <div>
                <label className="field-label" htmlFor="login-email">
                  Email
                </label>
                <input
                  id="login-email"
                  className="input"
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  aria-invalid={wrongDetails}
                  aria-describedby={error ? 'login-error' : undefined}
                  required
                />
              </div>

              <div>
                <label className="field-label" htmlFor="login-password">
                  Password
                </label>
                <input
                  id="login-password"
                  className="input"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  aria-invalid={wrongDetails}
                  aria-describedby={error ? 'login-error' : undefined}
                  required
                />
              </div>

              {error && (
                <p id="login-error" className="error-text" role="alert">
                  {error}
                </p>
              )}

              <button type="submit" className="btn pill-primary login-submit" disabled={loading}>
                {loading ? 'Logging in…' : 'Log in'}
              </button>
            </form>
          </div>
        </main>
      </div>
    </div>
  )
}

export default LoginPage
