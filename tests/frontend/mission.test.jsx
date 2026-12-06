import { act, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { POLL_MS } from '../../frontend/src/useMission.js'
import { detail, failure, offline, reply, renderApp, steps } from './server.jsx'

const PATH = '/missions/MIS-0001'
const ROUTE = 'GET /api/missions/MIS-0001'

const notice = () => screen.findByText((_, element) => element?.getAttribute('aria-live') === 'polite')

async function tick() {
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS))
}

test('the status is followed until the mission ends, then the polling stops (F-05)', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const { server } = renderApp(PATH, {
    [ROUTE]: [
      reply(200, detail({ status: 'QUEUED' })),
      reply(200, detail({ status: 'TO_PICKUP', steps: steps('RUNNING'), current_step_id: 'STEP-01' })),
      reply(200, detail({ status: 'COMPLETED', is_final: true, delivered: true, steps: steps(...Array(5).fill('SUCCEEDED')) })),
    ],
  })
  expect(await notice()).toHaveTextContent("En cours : en file d'attente.")
  await tick()
  expect(await screen.findByText('Vers le point de collecte', { selector: '.badge' })).toBeInTheDocument()
  expect(screen.getByText('Aller au point de collecte').closest('li')).toHaveTextContent('En cours')
  await tick()
  expect(await notice()).toHaveTextContent('Livraison effectuée, robot revenu à sa base.')
  const calls = server.sent(ROUTE).length
  await tick()
  await tick()
  expect(server.sent(ROUTE)).toHaveLength(calls)
})

test('a refusal shows its reason and says the robot did not move (T-02)', async () => {
  renderApp(PATH, {
    [ROUTE]: reply(200, detail({ status: 'REJECTED', is_final: true, reason_code: 'NOT_ALLOWED' })),
  })
  expect(await notice()).toHaveTextContent('Demande refusée. Votre rôle ne permet pas cette demande.')
  expect(screen.getByText(/le robot n’a reçu aucun ordre/)).toBeInTheDocument()
})

test('an unknown reason code is still shown', async () => {
  renderApp(PATH, { [ROUTE]: reply(200, detail({ status: 'REJECTED', is_final: true, reason_code: 'NEW_CODE' })) })
  expect(await notice()).toHaveTextContent('NEW_CODE')
})

test('a failed return is an incident, never a completion (T-10)', async () => {
  renderApp(PATH, {
    [ROUTE]: reply(
      200,
      detail({
        status: 'INTERRUPTED',
        is_final: true,
        delivered: true,
        reason_code: 'NAVIGATION_FAILED',
        steps: steps('SUCCEEDED', 'SUCCEEDED', 'SUCCEEDED', 'SUCCEEDED', 'FAILED'),
      }),
    ),
  })
  expect(await notice()).toHaveTextContent('Livraison effectuée, mais le robot n’a pas pu revenir à sa base.')
  expect(screen.queryByText('Terminée', { selector: '.badge' })).not.toBeInTheDocument()
  expect(screen.getByText('Retour à la base').closest('li')).toHaveTextContent('Échec')
})

test('an interrupted mission that was not delivered says so (T-07)', async () => {
  renderApp(PATH, {
    [ROUTE]: reply(200, detail({ status: 'INTERRUPTED', is_final: true, reason_code: 'NAVIGATION_FAILED' })),
  })
  expect(await notice()).toHaveTextContent('l’objet n’a pas été livré')
})

test('details show who asked for what, where and when (F-03)', async () => {
  renderApp(PATH, {
    [ROUTE]: reply(
      200,
      detail({
        status: 'COMPLETED',
        is_final: true,
        item_id: 'kit_pansement',
        dropoff_zone_id: 'salle_204',
        events: [
          { type: 'STATUS', source: 'USR-001', from_status: null, to_status: 'CREATED', reason_code: null, step_id: null, message: null, created_at: '2026-12-06T09:30:00+00:00' },
        ],
      }),
    ),
  })
  const facts = within(await screen.findByLabelText('Détails de la mission'))
  expect(facts.getByText('Amina Démo (USR-001)')).toBeInTheDocument()
  expect(facts.getByText('kit_pansement')).toBeInTheDocument()
  expect(facts.getByText('salle 204')).toBeInTheDocument()
  expect(screen.getByText(/Journal de la mission \(1\)/)).toBeInTheDocument()
})

test('a lost connection is shown and retried without losing the last known state', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderApp(PATH, { [ROUTE]: [reply(200, detail({ status: 'QUEUED' })), offline, reply(200, detail({ status: 'QUEUED' }))] })
  await notice()
  await tick()
  expect(await screen.findByText(/Connexion perdue/)).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Mission MIS-0001' })).toBeInTheDocument()
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 2))
  expect(screen.queryByText(/Connexion perdue/)).not.toBeInTheDocument()
})

test('an unknown mission is reported', async () => {
  renderApp('/missions/MIS-9999', { 'GET /api/missions/MIS-9999': failure(404, 'MISSION_NOT_FOUND') })
  expect(await screen.findByRole('heading', { name: 'Mission introuvable' })).toBeInTheDocument()
})
