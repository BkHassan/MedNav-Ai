import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { useAuth } from '../auth.js'
import StatusBadge from '../components/StatusBadge.jsx'
import { MISSION_STATUSES, formatDateTime, zoneOf } from '../labels.js'

const PER_PAGE = 20

/** Shared history (F-03, F-04). The filters live in the address, so a refresh keeps them. */
export default function HistoryPage() {
  const { user } = useAuth()
  const [params, setParams] = useSearchParams()
  const filters = {
    q: params.get('q') ?? '',
    status: params.get('status') ?? '',
    requested_by: params.get('requested_by') ?? '',
    page: Number(params.get('page')) || 1,
  }
  const [result, setResult] = useState({ page: null, error: null, for: null })
  const request = params.toString()

  useEffect(() => {
    const controller = new AbortController()
    const query = Object.fromEntries(new URLSearchParams(request))
    api
      .missions({ ...query, per_page: PER_PAGE }, controller.signal)
      .then((page) => setResult({ page, error: null, for: request }))
      .catch((error) => error.name !== 'AbortError' && setResult({ page: null, error, for: request }))
    return () => controller.abort()
  }, [request])

  /** Change some filters; any change of filter goes back to page 1. */
  function apply(changes) {
    const next = { ...filters, page: 1, ...changes }
    setParams(Object.entries(next).filter(([key, value]) => value && !(key === 'page' && value === 1)))
  }

  const loading = result.for !== request
  const page = loading ? null : result.page

  return (
    <section className="card">
      <h1>Historique commun</h1>
      <form
        className="filters"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          apply({ q: new FormData(event.currentTarget).get('q').trim() })
        }}
      >
        <label className="field filters__search">
          <span>Rechercher</span>
          <span className="filters__row">
            <input key={filters.q} name="q" type="search" defaultValue={filters.q} maxLength={100} placeholder="Article, salle, nom…" />
            <button type="submit" className="button">
              Rechercher
            </button>
          </span>
        </label>
        <label className="field">
          <span>Statut</span>
          <select value={filters.status} onChange={(event) => apply({ status: event.target.value })}>
            <option value="">Tous</option>
            {Object.entries(MISSION_STATUSES).map(([status, { label }]) => (
              <option key={status} value={status}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={filters.requested_by === user.user_id}
            onChange={(event) => apply({ requested_by: event.target.checked ? user.user_id : '' })}
          />
          Uniquement mes demandes
        </label>
      </form>

      {loading && <p role="status">Chargement…</p>}
      {!loading && result.error && (
        <p className="alert alert--danger" role="alert">
          {result.error.code === 'VALIDATION_ERROR' ? 'Filtre invalide.' : 'Impossible de charger l’historique.'}
        </p>
      )}
      {page && page.total === 0 && <p className="muted">Aucune mission ne correspond.</p>}
      {page && page.total > 0 && (
        <>
          <table className="history">
            <caption className="visually-hidden">Missions, de la plus récente à la plus ancienne</caption>
            <thead className="visually-hidden">
              <tr>
                <th scope="col">Mission</th>
                <th scope="col">Demandeuse</th>
                <th scope="col">Article</th>
                <th scope="col">Destination</th>
                <th scope="col">Statut</th>
                <th scope="col">Date</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((mission) => (
                <tr key={mission.mission_id}>
                  <td data-label="Mission">
                    <Link to={`/missions/${mission.mission_id}`}>{mission.mission_id}</Link>
                  </td>
                  <td data-label="Demandeuse">{mission.author_name}</td>
                  <td data-label="Article">{mission.item_id ?? mission.item_query ?? '—'}</td>
                  <td data-label="Destination">
                    {mission.dropoff_zone_id ? zoneOf(mission.dropoff_zone_id) : (mission.destination_query ?? '—')}
                  </td>
                  <td data-label="Statut">
                    <StatusBadge status={mission.status} />
                  </td>
                  <td data-label="Date">{formatDateTime(mission.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav className="pager" aria-label="Pages de l’historique">
            <button type="button" className="button" disabled={page.page <= 1} onClick={() => apply({ ...filters, page: page.page - 1 })}>
              Précédent
            </button>
            <span>
              Page {page.page} sur {page.pages} · {page.total} mission{page.total > 1 ? 's' : ''}
            </span>
            <button
              type="button"
              className="button"
              disabled={page.page >= page.pages}
              onClick={() => apply({ ...filters, page: page.page + 1 })}
            >
              Suivant
            </button>
          </nav>
        </>
      )}
    </section>
  )
}
