/**
 * A fake Flask for the tests: answers fetch with contract A bodies and keeps
 * the requests it received.
 */

import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import App from '../../frontend/src/App.jsx'
import AuthProvider from '../../frontend/src/AuthProvider.jsx'

export const AMINA = { user_id: 'USR-001', username: 'amina.standard', full_name: 'Amina Démo', role: 'STANDARD' }

export const reply = (status, body) => ({ status, body })
export const failure = (status, code) => reply(status, { error: { code, message: code } })
export const offline = () => {
  throw new TypeError('Failed to fetch')
}

export function summary(overrides = {}) {
  return {
    mission_id: 'MIS-0001',
    status: 'CREATED',
    is_final: false,
    reason_code: null,
    requested_by: 'USR-001',
    author_name: 'Amina Démo',
    command: 'Apporte un kit de pansement à la salle 204',
    item_query: null,
    item_id: null,
    destination_query: null,
    dropoff_zone_id: null,
    delivered: false,
    created_at: '2026-12-06T09:30:00+00:00',
    finished_at: null,
    ...overrides,
  }
}

export function detail(overrides = {}) {
  return {
    ...summary(),
    pickup_zone_id: null,
    queued_at: null,
    started_at: null,
    current_step_id: null,
    steps: [],
    events: [],
    ...overrides,
  }
}

const ROUTE = ['NAVIGATE_PICKUP', 'LOAD', 'NAVIGATE_DROPOFF', 'UNLOAD', 'NAVIGATE_HOME']

/** The five steps of a delivery; statuses: one per step, null for "not started". */
export function steps(...statuses) {
  return ROUTE.map((type, index) => ({
    step_id: `STEP-0${index + 1}`,
    order: index + 1,
    type,
    zone_id: ['stock', 'stock', 'salle_204', 'salle_204', 'base_robot'][index],
    status: statuses[index] ?? null,
    navigation_status: null,
    started_at: null,
    finished_at: null,
  }))
}

/**
 * routes: { 'GET /api/auth/me': handler } where a handler is a reply, a list of
 * replies given in turn (the last one repeats), or a function of the request.
 */
export function fakeServer(routes) {
  const requests = []
  const turns = {}
  const fetch = vi.fn(async (url, init = {}) => {
    const method = init.method ?? 'GET'
    const { pathname, searchParams } = new URL(url, 'http://localhost')
    const request = {
      method,
      path: pathname,
      query: Object.fromEntries(searchParams),
      headers: init.headers ?? {},
      body: init.body ? JSON.parse(init.body) : undefined,
      credentials: init.credentials,
    }
    requests.push(request)
    const route = `${method} ${pathname}`
    let handler = routes[route] ?? failure(404, 'NOT_FOUND')
    if (Array.isArray(handler)) {
      turns[route] = (turns[route] ?? -1) + 1
      handler = handler[Math.min(turns[route], handler.length - 1)]
    }
    const answer = typeof handler === 'function' ? handler(request) : handler
    return new Response(answer.status === 204 ? null : JSON.stringify(answer.body), {
      status: answer.status,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetch)
  return { requests, sent: (route) => requests.filter((r) => `${r.method} ${r.path}` === route) }
}

/** Render the whole app at an address, signed in as Amina unless routes say otherwise. */
export function renderApp(path, routes = {}) {
  const server = fakeServer({ 'GET /api/auth/me': reply(200, AMINA), ...routes })
  const view = render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
  return { server, ...view }
}
