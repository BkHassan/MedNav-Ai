/**
 * The only module that talks to Flask (contract A, contracts/contract-a).
 * Paths are relative: the page and the API share one origin.
 */

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

/** How often an open mission is read again (contract A: until is_final). */
export const POLL_MS = 2000

let onUnauthorized = () => {}

/** Called with the ApiError whenever the server says the session is missing or expired. */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

async function request(method, path, { body, headers = {}, signal } = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(body !== undefined && { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError(0, 'NETWORK_ERROR', 'The server cannot be reached.')
  }
  if (response.status === 204) return null

  const data = await response.json().catch(() => null)
  if (response.ok) return data
  const error = new ApiError(
    response.status,
    data?.error?.code ?? `HTTP_${response.status}`,
    data?.error?.message ?? response.statusText,
  )
  if (response.status === 401 && path !== '/auth/login') onUnauthorized(error)
  throw error
}

/** Random key for Idempotency-Key. getRandomValues also works over plain HTTP on a phone. */
export function newIdempotencyKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export const api = {
  me: (signal) => request('GET', '/auth/me', { signal }),
  login: (username, password) => request('POST', '/auth/login', { body: { username, password } }),
  logout: () => request('POST', '/auth/logout'),
  createMission: (command, idempotencyKey) =>
    request('POST', '/missions', { body: { command }, headers: { 'Idempotency-Key': idempotencyKey } }),
  /** filters: page, per_page, q, status, requested_by; empty values are left out. */
  missions: (filters, signal) => {
    const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value))
    return request('GET', `/missions?${query}`, { signal })
  },
  mission: (missionId, signal) => request('GET', `/missions/${encodeURIComponent(missionId)}`, { signal }),
}
