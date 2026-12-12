import { createContext, useContext } from 'react'

export const AuthContext = createContext(null)

/**
 * { status: 'loading' | 'anonymous' | 'signed-in', user, notice, login, logout }
 * user is the body of GET /api/auth/me; the server re-checks the role on every call.
 */
export function useAuth() {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside <AuthProvider>')
  return auth
}
