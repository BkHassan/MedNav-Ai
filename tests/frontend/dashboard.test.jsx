import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { failure, offline, reply, renderApp, summary } from './server.jsx'

const COMMAND = 'Apporte un kit de pansement à la salle 204'
const POLL_MS = 5000
const CREATED = reply(201, { mission_id: 'MIS-0007', status: 'CREATED', requested_by: 'USR-001' })
const page = (items) => reply(200, { items, page: 1, per_page: 100, total: items.length, pages: items.length ? 1 : 0 })
const EMPTY = page([])

/** Local midnight of today plus `days`, as the API receives it. */
function midnight(days = 0) {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() + days).toISOString()
}

async function send(user, text = COMMAND) {
  const box = await screen.findByLabelText(/Que doit livrer/)
  await user.clear(box)
  await user.type(box, text)
  await user.click(screen.getByRole('button', { name: 'Envoyer la demande' }))
}

const rows = async () => within(await screen.findByRole('table')).getAllByRole('row').slice(1)

test('a sent request appears at the top of the day table, without leaving the page', async () => {
  const user = userEvent.setup()
  const mine = summary({ mission_id: 'MIS-0007', command: COMMAND })
  const { server } = renderApp('/', {
    'GET /api/missions': [page([summary({ mission_id: 'MIS-0006' })]), page([mine, summary({ mission_id: 'MIS-0006' })])],
    'POST /api/missions': CREATED,
  })
  await rows()
  await send(user, `  ${COMMAND}  `)
  expect(await screen.findByRole('status')).toHaveTextContent('Demande MIS-0007 envoyée')
  expect(screen.getByLabelText(/Que doit livrer/)).toHaveValue('')
  await vi.waitFor(async () => expect((await rows())[0]).toHaveTextContent('MIS-0007'))
  const [request] = server.sent('POST /api/missions')
  expect(request.body).toEqual({ command: COMMAND })
  expect(request.headers['Idempotency-Key']).toMatch(/^[0-9a-f]{32}$/)
})

test('sending again after a network error reuses the key, so no second mission', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', { 'GET /api/missions': EMPTY, 'POST /api/missions': [offline, CREATED] })
  await send(user)
  expect(await screen.findByRole('alert')).toHaveTextContent('elle ne sera pas créée deux fois')
  await user.click(screen.getByRole('button', { name: 'Envoyer la demande' }))
  expect(await screen.findByRole('status')).toHaveTextContent('MIS-0007')
  const [first, second] = server.sent('POST /api/missions')
  expect(second.headers['Idempotency-Key']).toBe(first.headers['Idempotency-Key'])
})

test('a changed command gets a new key', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', { 'GET /api/missions': EMPTY, 'POST /api/missions': offline })
  await send(user)
  await screen.findByRole('alert')
  await send(user, 'Apporte des gants à la salle 201')
  const [first, second] = server.sent('POST /api/missions')
  expect(second.headers['Idempotency-Key']).not.toBe(first.headers['Idempotency-Key'])
})

test('an empty command cannot be sent and the length is limited to the contract', async () => {
  renderApp('/', { 'GET /api/missions': EMPTY })
  const box = await screen.findByLabelText(/Que doit livrer/)
  expect(box).toHaveAttribute('maxlength', '300')
  expect(screen.getByRole('button', { name: 'Envoyer la demande' })).toBeDisabled()
})

test('a refused body is explained', async () => {
  const user = userEvent.setup()
  renderApp('/', { 'GET /api/missions': EMPTY, 'POST /api/missions': failure(400, 'VALIDATION_ERROR') })
  await send(user)
  expect(await screen.findByRole('alert')).toHaveTextContent('vide ou trop longue')
})

test('the table shows number, nurse, request, time and a simple status for every nurse of the day', async () => {
  const { server } = renderApp('/', {
    'GET /api/missions': page([
      summary({ mission_id: 'MIS-0004', author_name: 'Sara Démo', status: 'TO_DESTINATION' }),
      summary({ mission_id: 'MIS-0003', status: 'FAILED', is_final: true }),
      summary({ mission_id: 'MIS-0002', status: 'REJECTED', is_final: true, command: 'Apporte un médicament' }),
      summary({ mission_id: 'MIS-0001', status: 'COMPLETED', is_final: true }),
    ]),
  })
  const [first, second, third, fourth] = await rows()
  expect(within(first).getByRole('link', { name: 'MIS-0004' })).toHaveAttribute('href', '/missions/MIS-0004')
  expect(first).toHaveTextContent('Sara Démo')
  expect(first).toHaveTextContent('En cours')
  expect(second).toHaveTextContent('Échec')
  expect(third).toHaveTextContent('Apporte un médicament')
  expect(third).toHaveTextContent('Refusée')
  expect(fourth).toHaveTextContent('Validée')
  expect(screen.getByRole('heading', { name: 'Demandes d’aujourd’hui' })).toBeInTheDocument()
  expect(server.sent('GET /api/missions')[0].query).toEqual({
    since: midnight(0),
    until: midnight(1),
    page: '1',
    per_page: '100',
  })
})

test('earlier days can be opened, and the table of today comes back', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', { 'GET /api/missions': EMPTY })
  expect(await screen.findByText('Aucune demande ce jour-là.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Jour suivant/ })).toBeDisabled()

  await user.click(screen.getByRole('button', { name: /Jour précédent/ }))
  expect(await screen.findByRole('heading', { name: 'Demandes d’hier' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: /Jour précédent/ }))
  await screen.findByRole('heading', { name: 'Demandes du jour' })
  const last = server.sent('GET /api/missions').at(-1).query
  expect([last.since, last.until]).toEqual([midnight(-2), midnight(-1)])

  await user.click(screen.getByRole('button', { name: /Jour suivant/ }))
  await user.click(screen.getByRole('button', { name: /Jour suivant/ }))
  expect(await screen.findByRole('heading', { name: 'Demandes d’aujourd’hui' })).toBeInTheDocument()
})

test('only the table of today refreshes itself', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  const { server } = renderApp('/', { 'GET /api/missions': EMPTY })
  await screen.findByText('Aucune demande ce jour-là.')
  const count = () => server.sent('GET /api/missions').length
  const before = count()
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS))
  expect(count()).toBe(before + 1)

  await user.click(screen.getByRole('button', { name: /Jour précédent/ }))
  await screen.findByRole('heading', { name: 'Demandes d’hier' })
  const yesterday = count()
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 3))
  expect(count()).toBe(yesterday)
})
