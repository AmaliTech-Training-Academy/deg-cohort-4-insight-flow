import Logo from './Logo'
import type { CurrentUser } from '../api'

// The pages of the app. 'sales' (the sales behind the figures) opens from the Overview.
export type Page = 'overview' | 'imports' | 'sales'

type HeaderProps = {
  user: CurrentUser | null
  currentPage: Page
  isAdmin: boolean
  onNavigate: (page: Page) => void
  onLogout: () => void
}

// Top bar: logo and page links on the left, who is logged in on the right.
function Header({ user, currentPage, isAdmin, onNavigate, onLogout }: HeaderProps) {
  // aria-current tells screen readers (and our CSS) which page is open.
  function current(page: Page) {
    return currentPage === page ? 'page' : undefined
  }

  return (
    <header className="topbar">
      <div className="container topbar-inner">
        <div className="topbar-left">
          <Logo />
          <nav className="main-nav" aria-label="Main">
            {/* Admin pages are only shown to admins (US-13). */}
            {isAdmin && (
              <button
                type="button"
                className="nav-link"
                aria-current={current('imports')}
                onClick={() => onNavigate('imports')}
              >
                Data imports
              </button>
            )}

            {/* Second in the bar, but still the page that opens after logging in (see App). */}
            <button
              type="button"
              className="nav-link"
              aria-current={current('overview')}
              onClick={() => onNavigate('overview')}
            >
              Overview
            </button>
          </nav>
        </div>

        <div className="topbar-user">
          {user && (
            <span>
              {user.email}, {user.role}
            </span>
          )}
          <button type="button" className="btn btn-small pill-secondary" onClick={onLogout}>
            Log out
          </button>
        </div>
      </div>
    </header>
  )
}

export default Header
