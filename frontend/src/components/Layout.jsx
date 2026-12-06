import { NavLink, Outlet } from 'react-router'
import { useAuth } from '../auth.js'
import { ROLES } from '../labels.js'

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="app">
      <header className="app-header">
        <div className="app-header__top">
          <span className="brand">MedNav AI</span>
          <div className="account">
            <span>
              {user.full_name} <span className="account__role">· {ROLES[user.role] ?? user.role}</span>
            </span>
            {/* The local session ends even if the server cannot be reached. */}
            <button type="button" className="button button--quiet" onClick={() => logout().catch(() => {})}>
              Se déconnecter
            </button>
          </div>
        </div>
        <nav aria-label="Navigation principale" className="tabs">
          <NavLink to="/" end className="tab">
            Nouvelle demande
          </NavLink>
          <NavLink to="/historique" className="tab">
            Historique
          </NavLink>
        </nav>
      </header>
      <main className="app-main">
        <Outlet />
      </main>
      <footer className="app-footer">
        Prototype de simulation : robot virtuel, données fictives, aucun objet réellement transporté.
      </footer>
    </div>
  )
}
