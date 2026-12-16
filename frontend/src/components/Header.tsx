import type { CurrentUser } from '../api'

type HeaderProps = {
  user: CurrentUser | null
  onLogout: () => void
}

function Header({ user, onLogout }: HeaderProps) {
  return (
    <header className="header">
      <span className="logo">InsightFlow</span>
      <div className="header-right">
        {user && (
          <span className="user-info">
            {user.email} <span className="role-badge">{user.role}</span>
          </span>
        )}
        <button className="logout-button" onClick={onLogout}>
          Log out
        </button>
      </div>
    </header>
  )
}

export default Header
