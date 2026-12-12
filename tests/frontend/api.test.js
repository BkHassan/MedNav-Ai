import { describe, expect, test, vi } from 'vitest'
import { ApiError, api, newIdempotencyKey, setUnauthorizedHandler } from '../../frontend/src/api.js'
import { failure, fakeServer, offline, reply } from './server.jsx'

describe('requests follow contract A', () => {
  test('a mission is created with the command and its idempotency key', async () => {
    const server = fakeServer({ 'POST /api/missions': reply(201, { mission_id: 'MIS-0001' }) })
    await api.createMission('Apporte un kit', 'key-1')
    const [request] = server.requests
    expect(request.body).toEqual({ command: 'Apporte un kit' })
    expect(request.headers).toMatchObject({ 'Content-Type': 'application/json', 'Idempotency-Key': 'key-1' })
    expect(request.credentials).toBe('same-origin')
  })

  test('history filters without a value are left out of the address', async () => {
    const server = fakeServer({ 'GET /api/missions': reply(200, { items: [] }) })
    await api.missions({ q: 'kit', status: '', requested_by: undefined, page: 2, per_page: 20 })
    expect(server.requests[0].query).toEqual({ q: 'kit', page: '2', per_page: '20' })
  })

  test('a mission id is escaped in the path', async () => {
    const server = fakeServer({})
    await api.mission('MIS-0001/../x').catch(() => {})
    expect(server.requests[0].path).toBe('/api/missions/MIS-0001%2F..%2Fx')
  })

  test('logout answers 204 without a body', async () => {
    fakeServer({ 'POST /api/auth/logout': reply(204) })
    await expect(api.logout()).resolves.toBeNull()
  })
})

describe('errors', () => {
  test('carry the HTTP status and the contract code', async () => {
    fakeServer({ 'GET /api/missions/MIS-0009': failure(404, 'MISSION_NOT_FOUND') })
    const error = await api.mission('MIS-0009').catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect([error.status, error.code]).toEqual([404, 'MISSION_NOT_FOUND'])
  })

  test('a body that is not the contract format still gives an error code', async () => {
    vi.stubGlobal('fetch', async () => new Response('<html>proxy error</html>', { status: 502 }))
    const error = await api.me().catch((e) => e)
    expect([error.status, error.code]).toEqual([502, 'HTTP_502'])
  })

  test('an unreachable server is NETWORK_ERROR', async () => {
    fakeServer({ 'GET /api/auth/me': offline })
    expect((await api.me().catch((e) => e)).code).toBe('NETWORK_ERROR')
  })

  test('a 401 ends the session, except for a wrong password', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fakeServer({
      'GET /api/missions': failure(401, 'SESSION_EXPIRED'),
      'POST /api/auth/login': failure(401, 'INVALID_CREDENTIALS'),
    })
    await api.login('amina.standard', 'wrong').catch(() => {})
    expect(handler).not.toHaveBeenCalled()
    await api.missions({}).catch(() => {})
    expect(handler).toHaveBeenCalledWith(expect.objectContaining({ code: 'SESSION_EXPIRED' }))
    setUnauthorizedHandler(() => {})
  })
})

test('idempotency keys are random and fit the 64 ASCII characters of the contract', () => {
  const keys = new Set(Array.from({ length: 50 }, newIdempotencyKey))
  expect(keys.size).toBe(50)
  for (const key of keys) expect(key).toMatch(/^[0-9a-f]{32}$/)
})
