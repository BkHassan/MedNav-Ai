import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { reply, renderApp, summary } from './server.jsx'

function page(items, { page = 1, pages = 1, total = items.length } = {}) {
  return reply(200, { items, page, per_page: 20, total, pages })
}

const ROWS = [
  summary({
    mission_id: 'MIS-0002',
    author_name: 'Sara Démo',
    requested_by: 'USR-003',
    item_id: 'medicament_demo',
    dropoff_zone_id: 'salle_204',
    status: 'COMPLETED',
    is_final: true,
  }),
  summary({ item_query: 'ça', destination_query: 'salle 204', status: 'REJECTED', is_final: true }),
]

test('each mission shows author, item, destination, status and date (CdC 8.1, point 3)', async () => {
  renderApp('/historique', { 'GET /api/missions': page(ROWS) })
  const [first, second] = (await screen.findAllByRole('row')).slice(1)
  expect(within(first).getByRole('link', { name: 'MIS-0002' })).toHaveAttribute('href', '/missions/MIS-0002')
  for (const text of ['Sara Démo', 'medicament_demo', 'salle 204', 'Terminée']) {
    expect(within(first).getByText(text)).toBeInTheDocument()
  }
  // Before the semantic check, the words of the request are shown instead.
  expect(within(second).getByText('ça')).toBeInTheDocument()
  expect(within(second).getByText('Refusée')).toBeInTheDocument()
})

test('search, status and "my requests" are sent as the filters of contract A', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/historique', { 'GET /api/missions': page(ROWS) })
  await screen.findAllByRole('row')

  await user.type(screen.getByRole('searchbox'), '  pansement ')
  await user.click(screen.getByRole('button', { name: 'Rechercher' }))
  await user.selectOptions(screen.getByLabelText('Statut'), 'REJECTED')
  await user.click(screen.getByLabelText('Uniquement mes demandes'))

  const queries = server.sent('GET /api/missions').map((request) => request.query)
  expect(queries[0]).toEqual({ per_page: '20' })
  expect(queries.at(-1)).toEqual({ q: 'pansement', status: 'REJECTED', requested_by: 'USR-001', per_page: '20' })
})

test('filters come from the address, so a refresh keeps them', async () => {
  const { server } = renderApp('/historique?status=FAILED&q=kit', { 'GET /api/missions': page([]) })
  expect(await screen.findByText('Aucune mission ne correspond.')).toBeInTheDocument()
  expect(server.sent('GET /api/missions')[0].query).toEqual({ status: 'FAILED', q: 'kit', per_page: '20' })
  expect(screen.getByRole('searchbox')).toHaveValue('kit')
  expect(screen.getByLabelText('Statut')).toHaveValue('FAILED')
})

test('pages move forward and back, and a new filter returns to page 1', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/historique', {
    'GET /api/missions': ({ query }) => page(ROWS, { page: Number(query.page ?? 1), pages: 3, total: 45 }),
  })
  expect(await screen.findByText('Page 1 sur 3 · 45 missions')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Précédent' })).toBeDisabled()
  await user.click(screen.getByRole('button', { name: 'Suivant' }))
  expect(await screen.findByText('Page 2 sur 3 · 45 missions')).toBeInTheDocument()
  await user.selectOptions(screen.getByLabelText('Statut'), 'COMPLETED')
  expect(server.sent('GET /api/missions').at(-1).query).toEqual({ status: 'COMPLETED', per_page: '20' })
})

test('a failure to load is reported', async () => {
  renderApp('/historique', { 'GET /api/missions': reply(500, { error: { code: 'INTERNAL_SERVER_ERROR', message: '' } }) })
  expect(await screen.findByRole('alert')).toHaveTextContent('Impossible de charger l’historique.')
})
