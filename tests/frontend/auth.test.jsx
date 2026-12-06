import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test } from 'vitest'
import { AMINA, failure, reply, renderApp } from './server.jsx'

const ANONYMOUS = { 'GET /api/auth/me': failure(401, 'UNAUTHENTICATED') }

async function signIn(user, password = 'MedNav-dev-2026') {
  await user.type(screen.getByLabelText('Identifiant'), ' amina.standard ')
  await user.type(screen.getByLabelText('Mot de passe'), password)
  await user.click(screen.getByRole('button', { name: 'Se connecter' }))
}

test('without a session, every page leads to the login page', async () => {
  renderApp('/historique', ANONYMOUS)
  expect(await screen.findByRole('button', { name: 'Se connecter' })).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument() // no session yet is not an error
})

test('a valid session opens the dashboard directly (CdC 3.1, step 1)', async () => {
  renderApp('/')
  expect(await screen.findByRole('heading', { name: 'Nouvelle demande' })).toBeInTheDocument()
  expect(screen.getByText(/Amina Démo/)).toHaveTextContent('Infirmière standard')
})

test('signing in sends the trimmed username and returns to the page asked for', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/historique', {
    ...ANONYMOUS,
    'POST /api/auth/login': reply(200, AMINA),
    'GET /api/missions': reply(200, { items: [], page: 1, per_page: 20, total: 0, pages: 0 }),
  })
  await screen.findByLabelText('Identifiant')
  await signIn(user)
  expect(await screen.findByRole('heading', { name: 'Historique commun' })).toBeInTheDocument()
  expect(server.sent('POST /api/auth/login')[0].body).toEqual({
    username: 'amina.standard',
    password: 'MedNav-dev-2026',
  })
})

test('a wrong password is explained and the form stays usable', async () => {
  const user = userEvent.setup()
  renderApp('/', { ...ANONYMOUS, 'POST /api/auth/login': failure(401, 'INVALID_CREDENTIALS') })
  await screen.findByLabelText('Identifiant')
  await signIn(user, 'wrong')
  expect(await screen.findByRole('alert')).toHaveTextContent('Identifiant ou mot de passe incorrect.')
  expect(screen.getByRole('button', { name: 'Se connecter' })).toBeEnabled()
})

test('an expired session sends back to the login page with an explanation (T-09)', async () => {
  const user = userEvent.setup()
  renderApp('/', {
    'GET /api/missions': reply(200, { items: [], page: 1, per_page: 5, total: 0, pages: 0 }),
    'POST /api/missions': failure(401, 'SESSION_EXPIRED'),
  })
  await user.type(await screen.findByLabelText(/Que doit livrer/), 'Apporte un kit à la salle 204')
  await user.click(screen.getByRole('button', { name: 'Envoyer la demande' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Votre session a expiré')
  expect(screen.getByRole('button', { name: 'Se connecter' })).toBeInTheDocument()
})

test('logging out ends the session on the server and on screen', async () => {
  const user = userEvent.setup()
  const { server } = renderApp('/', {
    'GET /api/missions': reply(200, { items: [], page: 1, per_page: 5, total: 0, pages: 0 }),
    'POST /api/auth/logout': reply(204),
  })
  await user.click(await screen.findByRole('button', { name: 'Se déconnecter' }))
  expect(await screen.findByRole('button', { name: 'Se connecter' })).toBeInTheDocument()
  expect(server.sent('POST /api/auth/logout')).toHaveLength(1)
})
