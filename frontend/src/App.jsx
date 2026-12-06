import { Navigate, Route, Routes, useLocation } from 'react-router'
import { useAuth } from './auth.js'
import Layout from './components/Layout.jsx'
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
