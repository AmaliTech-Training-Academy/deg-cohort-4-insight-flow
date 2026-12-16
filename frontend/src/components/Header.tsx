type HeaderProps = {
  onLogout: () => void
}

function Header({ onLogout }: HeaderProps) {
  return (
    <header className="header">
      <span className="logo">InsightFlow</span>
      <button className="logout-button" onClick={onLogout}>
        Log out
      </button>
    </header>
  )
}

export default Header
