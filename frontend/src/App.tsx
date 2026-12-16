import { useEffect, useState } from 'react'
import Header from './components/Header'
import Aurora from './components/Aurora'
import LoginPage from './components/LoginPage'
import OverviewPage from './pages/OverviewPage'
import DataImportsPage from './pages/DataImportsPage'
import type { Page } from './components/Header'
import { getToken, logout, getCurrentUser, SessionExpiredError } from './api'
import type { CurrentUser } from './api'

function App() {
  // Logged in if a token is already saved (so a page refresh keeps you in).
  const [loggedIn, setLoggedIn] = useState(getToken() !== null)

  // Who is logged in (email and role). Empty until the backend answers.
  const [user, setUser] = useState<CurrentUser | null>(null)

  // After logging in (or on page load with a saved token), ask the backend who we are.
  useEffect(() => {
    if (!loggedIn) {
      return
    }
    getCurrentUser()
      .then((me) => setUser(me))
      .catch((error) => {
        // Token expired or invalid: go back to the login page.
        if (error instanceof SessionExpiredError) {
          setUser(null)
          setLoggedIn(false)
        }
      })
  }, [loggedIn])

  // Which page is open in the main area.
  const [page, setPage] = useState<Page>('overview')

  const isAdmin = user !== null && user.role === 'admin'

  async function handleLogout() {
    await logout()
    setUser(null)
    setPage('overview')
    setLoggedIn(false)
  }

  // Called by pages when the backend says the token has expired.
  function handleSessionExpired() {
    setUser(null)
    setPage('overview')
    setLoggedIn(false)
  }

  // Not logged in: show only the login page.
  if (!loggedIn) {
    return <LoginPage onLoginSuccess={() => setLoggedIn(true)} />
  }

  // Admin pages only for admins; everyone else always sees the overview.
  const showImports = page === 'imports' && isAdmin

  return (
    <div className={showImports ? 'app app-imports' : 'app app-overview'}>
      {/* The colour cloud behind the top of the page: taller on the Overview. */}
      <Aurora variant={showImports ? 'short' : 'tall'} />
      <Header
        user={user}
        currentPage={showImports ? 'imports' : 'overview'}
        isAdmin={isAdmin}
        onNavigate={setPage}
        onLogout={handleLogout}
      />
      <main>
        {showImports ? (
          <DataImportsPage onSessionExpired={handleSessionExpired} />
        ) : (
          <OverviewPage />
        )}
      </main>
    </div>
  )
}

export default App
