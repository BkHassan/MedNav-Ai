import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { detail, failure, offline, reply, renderApp, summary } from './server.jsx'

const COMMAND = 'Apporte un kit de pansement à la salle 204'
const EMPTY = reply(200, { items: [], page: 1, per_page: 5, total: 0, pages: 0 })
const CREATED = reply(201, { mission_id: 'MIS-0007', status: 'CREATED', requested_by: 'USR-001' })

async function send(user, text = COMMAND) {
  const box = await screen.findByLabelText(/Que doit livrer/)
  await user.clear(box)
  await user.type(box, text)
  await user.click(screen.getByRole('button', { name: 'Envoyer la demande' }))
}

test('sending a command opens the tracking of the new mission', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', {
    'GET /api/missions': EMPTY,
    'POST /api/missions': CREATED,
    'GET /api/missions/MIS-0007': reply(200, detail({ mission_id: 'MIS-0007', command: COMMAND })),
  })
  await send(user, `  ${COMMAND}  `)
  expect(await screen.findByRole('heading', { name: 'Mission MIS-0007' })).toBeInTheDocument()
  const [request] = server.sent('POST /api/missions')
  expect(request.body).toEqual({ command: COMMAND })
  expect(request.headers['Idempotency-Key']).toMatch(/^[0-9a-f]{32}$/)
})

test('sending again after a network error reuses the key, so no second mission', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', {
    'GET /api/missions': EMPTY,
    'POST /api/missions': [offline, CREATED],
    'GET /api/missions/MIS-0007': reply(200, detail({ mission_id: 'MIS-0007' })),
  })
  await send(user)
  expect(await screen.findByRole('alert')).toHaveTextContent('elle ne sera pas créée deux fois')
  await user.click(screen.getByRole('button', { name: 'Envoyer la demande' }))
  await screen.findByRole('heading', { name: 'Mission MIS-0007' })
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

test('the dashboard lists my own latest requests with their status', async () => {
  const { server } = renderApp('/', {
    'GET /api/missions': reply(200, {
      items: [summary({ mission_id: 'MIS-0003', status: 'QUEUED' }), summary({ status: 'COMPLETED', is_final: true })],
      page: 1,
      per_page: 5,
      total: 2,
      pages: 1,
    }),
  })
  const list = await screen.findByRole('list')
  expect(within(list).getAllByRole('link')).toHaveLength(2)
  expect(within(list).getByText("En file d'attente")).toBeInTheDocument()
  expect(server.sent('GET /api/missions')[0].query).toEqual({ requested_by: 'USR-001', per_page: '5' })
})
