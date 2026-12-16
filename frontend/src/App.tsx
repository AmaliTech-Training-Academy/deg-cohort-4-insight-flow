import { useEffect, useState } from 'react'
import Header from './components/Header'
import Sidebar from './components/Sidebar'
import LoginPage from './components/LoginPage'
import OverviewPage from './pages/OverviewPage'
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

  async function handleLogout() {
    await logout()
    setUser(null)
    setLoggedIn(false)
  }

  // Not logged in: show only the login page.
  if (!loggedIn) {
    return <LoginPage onLoginSuccess={() => setLoggedIn(true)} />
  }

  return (
    <div className="layout">
      <Header user={user} onLogout={handleLogout} />
      <Sidebar />
      <main className="content">
        <OverviewPage />
      </main>
    </div>
  )
}

export default App
