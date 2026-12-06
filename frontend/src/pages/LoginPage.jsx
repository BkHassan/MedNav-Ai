import { useState } from 'react'
import { Navigate, useLocation } from 'react-router'
import { useAuth } from '../auth.js'

const ERRORS = {
  INVALID_CREDENTIALS: 'Identifiant ou mot de passe incorrect.',
  NETWORK_ERROR: 'Le serveur ne répond pas. Réessayez dans un instant.',
}

export default function LoginPage() {
  const { status, notice, login } = useAuth()
  const location = useLocation()
  const [error, setError] = useState(null)
  const [pending, setPending] = useState(false)

  if (status === 'signed-in') return <Navigate to={location.state?.from?.pathname ?? '/'} replace />

  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setPending(true)
    setError(null)
    try {
      await login(form.get('username').trim(), form.get('password'))
    } catch (failure) {
      setError(ERRORS[failure.code] ?? 'La connexion a échoué. Réessayez.')
      setPending(false)
    }
  }

  const message = error ?? notice
  return (
    <main className="login">
      <form className="card login__card" onSubmit={submit} aria-describedby={message ? 'login-message' : undefined}>
        <h1 className="brand brand--large">MedNav AI</h1>
        <p className="muted">Demandes de livraison par robot, en simulation.</p>
        {message && (
          <p id="login-message" className="alert alert--danger" role="alert">
            {message}
          </p>
        )}
        <label className="field">
          <span>Identifiant</span>
          <input name="username" autoComplete="username" autoCapitalize="none" spellCheck="false" maxLength={64} required />
        </label>
        <label className="field">
          <span>Mot de passe</span>
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        <button type="submit" className="button button--primary" disabled={pending}>
          {pending ? 'Connexion…' : 'Se connecter'}
        </button>
      </form>
      <p className="app-footer">Prototype de simulation : données fictives uniquement.</p>
    </main>
  )
}
