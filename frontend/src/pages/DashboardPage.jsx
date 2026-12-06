import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, newIdempotencyKey } from '../api.js'
import { useAuth } from '../auth.js'
import StatusBadge from '../components/StatusBadge.jsx'
import { formatDateTime } from '../labels.js'

const MAX_LENGTH = 300 // contract A: MissionRequest.command
const ERRORS = {
  VALIDATION_ERROR: 'La demande est vide ou trop longue.',
  NETWORK_ERROR: 'Le serveur ne répond pas. Votre demande n’a peut-être pas été reçue : renvoyez-la, elle ne sera pas créée deux fois.',
}

export default function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [command, setCommand] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  // One key per command: sending it again after a network error returns the same mission.
  const key = useRef(null)

  async function submit(event) {
    event.preventDefault()
    key.current ??= newIdempotencyKey()
    setPending(true)
    setError(null)
    try {
      const mission = await api.createMission(command.trim(), key.current)
      navigate(`/missions/${mission.mission_id}`)
    } catch (failure) {
      setError(ERRORS[failure.code] ?? 'La demande n’a pas pu être envoyée. Réessayez.')
      setPending(false)
    }
  }

  function edit(event) {
    setCommand(event.target.value)
    key.current = null
  }

  return (
    <>
      <section className="card">
        <h1>Nouvelle demande</h1>
        <form onSubmit={submit}>
          <label className="field">
            <span>Que doit livrer le robot, et où ?</span>
            <textarea
              name="command"
              rows={3}
              maxLength={MAX_LENGTH}
              placeholder="Apporte un kit de pansement à la salle 204"
              value={command}
              onChange={edit}
              aria-describedby="command-help"
              required
            />
          </label>
          <p id="command-help" className="field__help">
            {command.length} / {MAX_LENGTH} caractères. Vos droits et le stock sont vérifiés par le serveur.
          </p>
          {error && (
            <p className="alert alert--danger" role="alert">
              {error}
            </p>
          )}
          <button type="submit" className="button button--primary" disabled={pending || !command.trim()}>
            {pending ? 'Envoi…' : 'Envoyer la demande'}
          </button>
        </form>
      </section>
      <MyRecentMissions userId={user.user_id} />
    </>
  )
}

function MyRecentMissions({ userId }) {
  const [page, setPage] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    api
      .missions({ requested_by: userId, per_page: 5 }, controller.signal)
      .then(setPage)
      .catch((error) => error.name !== 'AbortError' && setFailed(true))
    return () => controller.abort()
  }, [userId])

  return (
    <section className="card">
      <h2>Mes dernières demandes</h2>
      {failed && <p className="muted">Impossible de charger vos demandes.</p>}
      {!failed && !page && <p className="muted">Chargement…</p>}
      {page?.items.length === 0 && <p className="muted">Aucune demande pour l’instant.</p>}
      {page?.items.length > 0 && (
        <ul className="mission-list">
          {page.items.map((mission) => (
            <li key={mission.mission_id}>
              <Link to={`/missions/${mission.mission_id}`} className="mission-list__item">
                <span className="mission-list__command">{mission.command}</span>
                <span className="mission-list__meta">
                  <StatusBadge status={mission.status} /> {formatDateTime(mission.created_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Link to={`/historique?requested_by=${userId}`}>Voir tout mon historique</Link>
    </section>
  )
}
