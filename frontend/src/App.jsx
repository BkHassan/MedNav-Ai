import { NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { useAuth } from './auth.js'
import { ROLES } from './labels.js'
import DashboardPage from './pages/DashboardPage.jsx'
import HistoryPage from './pages/HistoryPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import MissionPage from './pages/MissionPage.jsx'

/** Routes of the app; main.jsx puts them in a BrowserRouter, the tests in a MemoryRouter. */
export default function App() {
  return (
    <Routes>
      <Route path="/connexion" element={<LoginPage />} />
      <Route
        element={
          <RequireSession>
            <Layout />
          </RequireSession>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="missions/:missionId" element={<MissionPage />} />
        <Route path="historique" element={<HistoryPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

function RequireSession({ children }) {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'loading') {
    return (
      <p className="page-message" role="status">
        Chargement…
      </p>
    )
  }
  if (status === 'anonymous') return <Navigate to="/connexion" replace state={{ from: location }} />
  return children
}

function Layout() {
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
            Tableau de bord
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
