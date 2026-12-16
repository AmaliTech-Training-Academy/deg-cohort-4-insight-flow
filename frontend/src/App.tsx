import { useEffect, useState } from 'react'
import Header from './components/Header'
import Sidebar from './components/Sidebar'
import LoginPage from './components/LoginPage'
import OverviewPage from './pages/OverviewPage'
import DataSourcesPage from './pages/DataSourcesPage'
import type { Page } from './components/Sidebar'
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

  return (
    <div className="layout">
      <Header user={user} onLogout={handleLogout} />
      <Sidebar currentPage={page} isAdmin={isAdmin} onNavigate={setPage} />
      <main className="content">
        {/* Admin pages only for admins; everyone else always sees the overview. */}
        {page === 'sources' && isAdmin ? (
          <DataSourcesPage onSessionExpired={handleSessionExpired} />
        ) : (
          <OverviewPage />
        )}
      </main>
    </div>
  )
}

export default App
