import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, setUnauthorizedHandler } from './api.js'
import { AuthContext } from './auth.js'

const EXPIRED = 'Votre session a expiré. Reconnectez-vous.'
const UNREACHABLE = 'Le serveur ne répond pas. Réessayez dans un instant.'

export default function AuthProvider({ children }) {
  const [session, setSession] = useState({ status: 'loading', user: null, notice: null })

  useEffect(() => {
    // Any 401 ends the session on this screen too (CdC 3.2: no anonymous command).
    setUnauthorizedHandler((error) =>
      setSession({
        status: 'anonymous',
        user: null,
        notice: error.code === 'SESSION_EXPIRED' ? EXPIRED : null,
      }),
    )
    const controller = new AbortController()
    api
      .me(controller.signal)
      .then((user) => setSession({ status: 'signed-in', user, notice: null }))
      .catch((error) => {
        if (error.name === 'AbortError' || error.status === 401) return
        setSession({ status: 'anonymous', user: null, notice: UNREACHABLE })
      })
    return () => {
      controller.abort()
      setUnauthorizedHandler(() => {})
    }
  }, [])

  const login = useCallback(async (username, password) => {
    const user = await api.login(username, password)
    setSession({ status: 'signed-in', user, notice: null })
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      setSession({ status: 'anonymous', user: null, notice: null })
    }
  }, [])

  const value = useMemo(() => ({ ...session, login, logout }), [session, login, logout])
  return <AuthContext value={value}>{children}</AuthContext>
}
