import { useEffect, useState } from 'react'
import Header from './components/Header'
import Aurora from './components/Aurora'
import LoginPage from './components/LoginPage'
import FailedRunBanner from './components/FailedRunBanner'
import OverviewPage from './pages/OverviewPage'
import DataImportsPage from './pages/DataImportsPage'
import SalesTracePage from './pages/SalesTracePage'
import type { Page } from './components/Header'
import { getToken, logout, getCurrentUser, SessionExpiredError } from './api'
import type { CurrentUser } from './api'

// Reads the page from the end of the address: "#imports" means Data imports,
// "#sales" the sales behind the figures, anything else means the Overview.
function pageFromAddress(): Page {
  if (window.location.hash === '#imports') {
    return 'imports'
  }
  if (window.location.hash === '#sales') {
    return 'sales'
  }
  return 'overview'
}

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

  // Which page is open in the main area. It starts from the address bar,
  // so a refresh on http://localhost:3000/#imports stays on Data imports.
  const [page, setPage] = useState<Page>(pageFromAddress())

  // The browser's Back and Forward buttons change the address: follow them.
  useEffect(() => {
    function handleAddressChange() {
      setPage(pageFromAddress())
    }
    window.addEventListener('hashchange', handleAddressChange)
    // When App goes away, stop listening.
    return () => window.removeEventListener('hashchange', handleAddressChange)
  }, [])

  // Open a page and write it in the address bar (#overview or #imports).
  function goToPage(next: Page) {
    setPage(next)
    window.location.hash = next
  }

  const isAdmin = user !== null && user.role === 'admin'

  async function handleLogout() {
    await logout()
    setUser(null)
    goToPage('overview')
    setLoggedIn(false)
  }

  // Called by pages when the backend says the token has expired.
  function handleSessionExpired() {
    setUser(null)
    goToPage('overview')
    setLoggedIn(false)
  }

  // After logging in, always start on the Overview.
  function handleLoginSuccess() {
    goToPage('overview')
    setLoggedIn(true)
  }

  // Not logged in: show only the login page.
  if (!loggedIn) {
    return <LoginPage onLoginSuccess={handleLoginSuccess} />
  }

  // The page actually shown. Data imports is for admins only;
  // the sales page is for everyone; anything else is the Overview.
  let shown: Page = 'overview'
  if (page === 'imports' && isAdmin) {
    shown = 'imports'
  } else if (page === 'sales') {
    shown = 'sales'
  }
  const showImports = shown === 'imports'

  // The tall colour cloud is only for the Overview.
  const cloud = shown === 'overview' ? 'tall' : 'short'

  return (
    <div className={shown === 'overview' ? 'app app-overview' : 'app app-imports'}>
      {/* The colour cloud behind the top of the page: taller on the Overview.
          The key gives each page its own cloud, so the new one fades in. */}
      <Aurora key={cloud} variant={cloud} />
      <Header
        user={user}
        // The sales page belongs to the Overview, so the Overview tab stays underlined.
        currentPage={showImports ? 'imports' : 'overview'}
        isAdmin={isAdmin}
        onNavigate={goToPage}
        onLogout={handleLogout}
      />
      {/* Admins only: a warning on every page when the newest pipeline run failed. */}
      {isAdmin && (
        <FailedRunBanner
          onView={showImports ? undefined : () => goToPage('imports')}
          onSessionExpired={handleSessionExpired}
        />
      )}
      <main>
        {shown === 'imports' && <DataImportsPage onSessionExpired={handleSessionExpired} />}
        {shown === 'sales' && (
          <SalesTracePage onSessionExpired={handleSessionExpired} onBack={() => goToPage('overview')} />
        )}
        {shown === 'overview' && (
          <OverviewPage onSessionExpired={handleSessionExpired} onOpenSales={() => goToPage('sales')} />
        )}
      </main>
    </div>
  )
}

export default App
