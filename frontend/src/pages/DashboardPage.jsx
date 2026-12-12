import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, newIdempotencyKey } from '../api.js'
import { formatDay, formatHour, outcomeOf } from '../labels.js'

const MAX_LENGTH = 300 // contract A: MissionRequest.command
const PER_PAGE = 100 // contract A: the largest page
const POLL_MS = 5000
const ERRORS = {
  VALIDATION_ERROR: 'La demande est vide ou trop longue.',
  NETWORK_ERROR: 'Le serveur ne répond pas. Votre demande n’a peut-être pas été reçue : renvoyez-la, elle ne sera pas créée deux fois.',
}

/** A day is "YYYY-MM-DD" in the phone's time zone. */
const toDay = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
const startOf = (day) => {
  const [year, month, date] = day.split('-').map(Number)
  return new Date(year, month - 1, date)
}
const shift = (day, days) => {
  const date = startOf(day)
  date.setDate(date.getDate() + days)
  return toDay(date)
}

/** CdC §8.1 point 2: send a request, then follow every request of the day in one table. */
export default function DashboardPage() {
  const [params, setParams] = useSearchParams()
  const today = useToday()
  const asked = params.get('jour')
  const day = asked && /^\d{4}-\d{2}-\d{2}$/.test(asked) && asked < today ? asked : today
  const [sent, setSent] = useState(0)

  function show(next) {
    setParams(next >= today ? {} : { jour: next })
  }

  return (
    <>
      <RequestForm
        onSent={() => {
          show(today)
          setSent((count) => count + 1)
        }}
      />
      <section className="card">
        <div className="day-picker">
          <button type="button" className="button" onClick={() => show(shift(day, -1))}>
            ◀ Jour précédent
          </button>
          <input type="date" aria-label="Jour affiché" value={day} max={today} onChange={(event) => event.target.value && show(event.target.value)} />
          <button type="button" className="button" disabled={day === today} onClick={() => show(shift(day, 1))}>
            Jour suivant ▶
          </button>
        </div>
        <h1>{day === today ? 'Demandes d’aujourd’hui' : day === shift(today, -1) ? 'Demandes d’hier' : 'Demandes du jour'}</h1>
        <p className="muted">
          {formatDay(startOf(day))}
          {day === today && ' · mis à jour automatiquement'}
        </p>
        <DayTable key={day} day={day} live={day === today} refresh={sent} />
      </section>
    </>
  )
}

/** Today's date, checked every few seconds: at midnight the table starts again from zero. */
function useToday() {
  const [today, setToday] = useState(() => toDay(new Date()))
  useEffect(() => {
    const timer = setInterval(() => setToday(toDay(new Date())), POLL_MS)
    return () => clearInterval(timer)
  }, [])
  return today
}

function RequestForm({ onSent }) {
  const [command, setCommand] = useState('')
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState(null)
  // One key per command: sending it again after a network error returns the same mission.
  const key = useRef(null)

  async function submit(event) {
    event.preventDefault()
    key.current ??= newIdempotencyKey()
    setPending(true)
    setMessage(null)
    try {
      const mission = await api.createMission(command.trim(), key.current)
      setMessage({ tone: 'success', text: `Demande ${mission.mission_id} envoyée : elle apparaît en haut du tableau.` })
      setCommand('')
      key.current = null
      onSent()
    } catch (failure) {
      setMessage({ tone: 'danger', text: ERRORS[failure.code] ?? 'La demande n’a pas pu être envoyée. Réessayez.' })
    }
    setPending(false)
  }

  return (
    <section className="card">
      <h2>Nouvelle demande</h2>
      <form onSubmit={submit}>
        <label className="field">
          <span>Que doit livrer le robot, et où ?</span>
          <textarea
            name="command"
            rows={2}
            maxLength={MAX_LENGTH}
            placeholder="Apporte un kit de pansement à la salle 204"
            value={command}
            onChange={(event) => {
              setCommand(event.target.value)
              key.current = null
            }}
            required
          />
        </label>
        {message && (
          <p className={`alert alert--${message.tone}`} role={message.tone === 'danger' ? 'alert' : 'status'}>
            {message.text}
          </p>
        )}
        <button type="submit" className="button button--primary" disabled={pending || !command.trim()}>
          {pending ? 'Envoi…' : 'Envoyer la demande'}
        </button>
      </form>
    </section>
  )
}

/** Every nurse's requests of one day, newest first. Today's table refreshes itself. */
function DayTable({ day, live, refresh }) {
  const [page, setPage] = useState(1)
  const [result, setResult] = useState({ data: null, failed: false })
  const [tick, setTick] = useState(0)

  useEffect(() => {
    if (!live) return undefined
    const timer = setInterval(() => setTick((count) => count + 1), POLL_MS)
    return () => clearInterval(timer)
  }, [live])

  useEffect(() => {
    const controller = new AbortController()
    const filters = {
      since: startOf(day).toISOString(),
      until: startOf(shift(day, 1)).toISOString(),
      page,
      per_page: PER_PAGE,
    }
    api
      .missions(filters, controller.signal)
      .then((data) => setResult({ data, failed: false }))
      .catch((error) => error.name !== 'AbortError' && setResult((last) => ({ ...last, failed: true })))
    return () => controller.abort()
  }, [day, page, tick, refresh])

  const { data, failed } = result
  if (!data) return <p role="status">{failed ? 'Impossible de charger les demandes. Nouvel essai…' : 'Chargement…'}</p>
  if (data.total === 0) return <p className="muted">Aucune demande ce jour-là.</p>

  return (
    <>
      {failed && <p className="alert alert--warning" role="status">Connexion perdue : le tableau peut être en retard.</p>}
      <table className="history">
        <caption className="visually-hidden">Demandes du jour, de la plus récente à la plus ancienne</caption>
        <thead className="visually-hidden">
          <tr>
            <th scope="col">N°</th>
            <th scope="col">Infirmière</th>
            <th scope="col">Demande</th>
            <th scope="col">Heure</th>
            <th scope="col">Statut</th>
          </tr>
        </thead>
        <tbody>
          {data.items.map((mission) => {
            const { label, tone } = outcomeOf(mission.status)
            return (
              <tr key={mission.mission_id}>
                <td data-label="N°">
                  <Link to={`/missions/${mission.mission_id}`}>{mission.mission_id}</Link>
                </td>
                <td data-label="Infirmière">{mission.author_name}</td>
                <td data-label="Demande" className="history__command">{mission.command}</td>
                <td data-label="Heure">{formatHour(mission.created_at)}</td>
                <td data-label="Statut">
                  <span className={`badge badge--${tone}`}>{label}</span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="muted">
        {data.total} demande{data.total > 1 ? 's' : ''}
      </p>
      {data.pages > 1 && (
        <nav className="pager" aria-label="Pages du tableau">
          <button type="button" className="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Précédent
          </button>
          <span>
            Page {data.page} sur {data.pages}
          </span>
          <button type="button" className="button" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>
            Suivant
          </button>
        </nav>
      )}
    </>
  )
}
