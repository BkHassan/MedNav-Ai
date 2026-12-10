import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { POLL_MS, api } from '../api.js'
import StatusBadge from '../components/StatusBadge.jsx'
import {
  STEP_STATUSES,
  STEP_TYPES,
  formatDateTime,
  formatTime,
  reasonOf,
  statusOf,
  zoneOf,
} from '../labels.js'

export default function MissionPage() {
  const { missionId } = useParams()
  // A new key starts a fresh view when the address changes to another mission.
  return <MissionView key={missionId} missionId={missionId} />
}

function MissionView({ missionId }) {
  const { mission, error } = useMission(missionId)

  if (error?.status === 404) {
    return (
      <section className="card">
        <h1>Mission introuvable</h1>
        <p>La mission {missionId} n’existe pas.</p>
        <Link to="/historique">Retour à l’historique</Link>
      </section>
    )
  }
  if (!mission) {
    return (
      <p className="page-message" role="status">
        {error ? 'Le serveur ne répond pas. Nouvel essai…' : 'Chargement…'}
      </p>
    )
  }

  return (
    <>
      <section className="card">
        <div className="card__header">
          <h1>Mission {mission.mission_id}</h1>
          <StatusBadge status={mission.status} />
        </div>
        <Notice mission={mission} />
        {error && (
          <p className="alert alert--warning" role="status">
            Connexion perdue : l’état affiché peut être en retard. Nouvel essai…
          </p>
        )}
        <blockquote className="command">« {mission.command} »</blockquote>
        <dl className="facts" aria-label="Détails de la mission">
          <div>
            <dt>Demandeuse</dt>
            <dd>
              {mission.author_name} ({mission.requested_by})
            </dd>
          </div>
          <div>
            <dt>Article</dt>
            <dd>{mission.item_id ?? mission.item_query ?? '—'}</dd>
          </div>
          <div>
            <dt>Destination</dt>
            <dd>{mission.dropoff_zone_id ? zoneOf(mission.dropoff_zone_id) : (mission.destination_query ?? '—')}</dd>
          </div>
          <div>
            <dt>Livraison virtuelle</dt>
            <dd>{mission.delivered ? 'Confirmée' : 'Non'}</dd>
          </div>
          <div>
            <dt>Créée</dt>
            <dd>{formatDateTime(mission.created_at)}</dd>
          </div>
          <div>
            <dt>Terminée</dt>
            <dd>{formatDateTime(mission.finished_at)}</dd>
          </div>
        </dl>
      </section>

      <section className="card">
        <h2>Progression</h2>
        <Steps mission={mission} />
      </section>

      <section className="card">
        <details>
          <summary>Journal de la mission ({mission.events.length})</summary>
          <ol className="journal">
            {mission.events.map((event, index) => (
              <li key={index}>
                <time dateTime={event.created_at}>{formatTime(event.created_at)}</time>{' '}
                <strong>{event.type}</strong>
                {event.to_status && ` → ${statusOf(event.to_status).label}`}
                {event.step_id && ` (${event.step_id})`}
                {event.reason_code && ` · ${event.reason_code}`}
                <span className="muted"> · {event.source}</span>
              </li>
            ))}
          </ol>
        </details>
      </section>

      <Link to="/" className="button">
        Nouvelle demande
      </Link>
    </>
  )
}

/** In-app notification of the outcome (CdC 3.2, F-05, F-09). */
function Notice({ mission }) {
  const reason = reasonOf(mission.reason_code)
  const [tone, text] = {
    COMPLETED: ['success', 'Livraison effectuée, robot revenu à sa base.'],
    REJECTED: ['warning', `Demande refusée. ${reason ?? ''}`],
    FAILED: ['danger', `Échec : rien n’a été livré. ${reason ?? ''}`],
    INTERRUPTED: mission.delivered
      ? ['danger', `Livraison effectuée, mais le robot n’a pas pu revenir à sa base. ${reason ?? ''}`]
      : ['danger', `Mission interrompue : l’objet n’a pas été livré. ${reason ?? ''}`],
  }[mission.status] ?? ['progress', `En cours : ${statusOf(mission.status).label.toLowerCase()}.`]

  return (
    <p className={`alert alert--${tone}`} role="status" aria-live="polite">
      {text.trim()}
    </p>
  )
}

function Steps({ mission }) {
  if (mission.steps.length === 0) {
    return (
      <p className="muted">
        {mission.is_final
          ? 'Aucun déplacement : le robot n’a reçu aucun ordre.'
          : 'Demande en cours d’analyse : les étapes apparaîtront une fois la demande vérifiée.'}
      </p>
    )
  }
  return (
    <ol className="steps">
      {mission.steps.map((step) => (
        <li key={step.step_id} className={`step step--${(step.status ?? 'pending').toLowerCase()}`}>
          <span className="step__marker" aria-hidden="true" />
          <span className="step__text">
            {STEP_TYPES[step.type] ?? step.type} <span className="muted">· {zoneOf(step.zone_id)}</span>
          </span>
          <span className="step__status">{STEP_STATUSES[step.status] ?? 'À venir'}</span>
        </li>
      ))}
    </ol>
  )
}

/**
 * The mission's detail, read again every POLL_MS until is_final (contract A).
 * A network error is shown and retried; 401 and 404 stop the polling.
 */
function useMission(missionId) {
  const [state, setState] = useState({ mission: null, error: null })

  useEffect(() => {
    const controller = new AbortController()
    let timer

    async function load() {
      try {
        const mission = await api.mission(missionId, controller.signal)
        setState({ mission, error: null })
        if (!mission.is_final) timer = setTimeout(load, POLL_MS)
      } catch (error) {
        if (error.name === 'AbortError') return
        setState((previous) => ({ ...previous, error }))
        if (error.status !== 401 && error.status !== 404) timer = setTimeout(load, POLL_MS * 2)
      }
    }

    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [missionId])

  return state
}
