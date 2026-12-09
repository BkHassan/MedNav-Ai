/** French wording of the codes of contract A. Unknown codes are shown as they are. */

// tone: colour of the badge (see styles.css).
export const MISSION_STATUSES = {
  CREATED: { label: 'Créée', tone: 'neutral' },
  INTERPRETING: { label: 'Interprétation', tone: 'neutral' },
  VALIDATING: { label: 'Vérification', tone: 'neutral' },
  QUEUED: { label: "En file d'attente", tone: 'neutral' },
  TO_PICKUP: { label: 'Vers le point de collecte', tone: 'progress' },
  PICKING_UP: { label: 'Chargement virtuel', tone: 'progress' },
  TO_DESTINATION: { label: 'Vers la destination', tone: 'progress' },
  DELIVERING: { label: 'Livraison virtuelle', tone: 'progress' },
  RETURNING: { label: 'Retour à la base', tone: 'progress' },
  COMPLETED: { label: 'Terminée', tone: 'success' },
  REJECTED: { label: 'Refusée', tone: 'warning' },
  FAILED: { label: 'Échec', tone: 'danger' },
  INTERRUPTED: { label: 'Interrompue', tone: 'danger' },
}

export const STEP_TYPES = {
  NAVIGATE_PICKUP: 'Aller au point de collecte',
  LOAD: 'Chargement virtuel',
  NAVIGATE_DROPOFF: 'Aller à la destination',
  UNLOAD: 'Livraison virtuelle',
  NAVIGATE_HOME: 'Retour à la base',
}

export const STEP_STATUSES = {
  RUNNING: 'En cours',
  SUCCEEDED: 'Terminée',
  FAILED: 'Échec',
  CANCELED: 'Annulée',
}

export const ROLES = {
  STANDARD: 'Infirmière standard',
  MAJEURE: 'Infirmière majeure',
}

// The shared list of reason codes is still provisional (contract A).
export const REASONS = {
  NEEDS_CLARIFICATION: 'Demande ambiguë : précisez l’objet et la salle.',
  UNKNOWN_ITEM: 'Objet introuvable dans le catalogue.',
  UNKNOWN_LOCATION: 'Destination inconnue.',
  NOT_ALLOWED: 'Votre rôle ne permet pas cette demande.',
  OUT_OF_STOCK: 'Stock insuffisant.',
  // Codes of Yahya's semantic service (semantic_service.py)
  NOT_AUTHORIZED: 'Votre rôle ne permet pas cette demande.',
  ITEM_NOT_FOUND: 'Objet introuvable dans le catalogue.',
  AMBIGUOUS_ITEM: 'Plusieurs objets correspondent : précisez l’objet.',
  ITEM_ID_NOT_CONFIGURED: 'Objet pas encore configuré pour le robot.',
  DESTINATION_NOT_FOUND: 'Destination inconnue.',
  AMBIGUOUS_DESTINATION: 'Plusieurs destinations correspondent : précisez la salle.',
  POSE_NOT_FOUND: 'Position du lieu pas encore connue du robot.',
  PLAN_REJECTED: 'Aucun trajet possible pour cette demande.',
  NAVIGATION_FAILED: 'Le robot n’a pas pu atteindre sa destination.',
  NAVIGATION_CANCELED: 'Le déplacement du robot a été annulé.',
  NAVIGATION_TIMEOUT: 'Le robot n’a pas répondu à temps.',
  SERVICE_TIMEOUT: 'Un service n’a pas répondu à temps.',
  SERVICE_UNAVAILABLE: 'Un service est indisponible.',
  INVALID_RESPONSE: 'Un service a donné une réponse invalide.',
}

export const statusOf = (status) => MISSION_STATUSES[status] ?? { label: status, tone: 'neutral' }

/** The day table shows four simple outcomes; the exact CdC status stays on the mission page. */
export function outcomeOf(status) {
  if (status === 'COMPLETED') return { label: 'Validée', tone: 'success' }
  if (status === 'REJECTED') return { label: 'Refusée', tone: 'warning' }
  if (status === 'FAILED' || status === 'INTERRUPTED') return { label: 'Échec', tone: 'danger' }
  return MISSION_STATUSES[status] ? { label: 'En cours', tone: 'progress' } : statusOf(status)
}
export const reasonOf = (code) => (code ? (REASONS[code] ?? code) : null)
export const zoneOf = (zoneId) => zoneId?.replaceAll('_', ' ') ?? '—'

const dateTime = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'short', timeStyle: 'short' })
const time = new Intl.DateTimeFormat('fr-FR', { timeStyle: 'medium' })
const hour = new Intl.DateTimeFormat('fr-FR', { timeStyle: 'short' })
const longDay = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

/** Dates arrive in UTC and are shown in the phone's time zone. */
export const formatDateTime = (iso) => (iso ? dateTime.format(new Date(iso)) : '—')
export const formatTime = (iso) => (iso ? time.format(new Date(iso)) : '—')
export const formatHour = (iso) => (iso ? hour.format(new Date(iso)) : '—')
export const formatDay = (date) => longDay.format(date)
