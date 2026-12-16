// The pages the sidebar can open.
export type Page = 'overview' | 'imports'

type SidebarProps = {
  currentPage: Page
  isAdmin: boolean
  onNavigate: (page: Page) => void
}

function Sidebar({ currentPage, isAdmin, onNavigate }: SidebarProps) {
  // Highlight the link of the page that is open.
  function linkClass(page: Page): string {
    return currentPage === page ? 'nav-link active' : 'nav-link'
  }

  return (
    <nav className="sidebar">
      <button className={linkClass('overview')} onClick={() => onNavigate('overview')}>
        Overview
      </button>

      {/* Admin links are only shown to admins (US-13). */}
      {isAdmin && (
        <>
          <p className="nav-section">Admin</p>
          <button className={linkClass('imports')} onClick={() => onNavigate('imports')}>
            Data imports
          </button>
        </>
      )}
    </nav>
  )
}

export default Sidebar
