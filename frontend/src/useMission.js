import { useEffect, useState } from 'react'
import { api } from './api.js'

export const POLL_MS = 2000

/**
 * The mission's detail, read again every POLL_MS until is_final (contract A).
 * A network error is shown and retried; 401 and 404 stop the polling.
 */
export function useMission(missionId) {
  const [state, setState] = useState({ mission: null, error: null })

  useEffect(() => {
    const controller = new AbortController()
    let timer

    async function load() {
      try {
        const mission = await api.mission(missionId, controller.signal)
        setState({ mission, error: null })
        if (!mission.is_final) timer = setTimeout(load, POLL_MS)
      } catch (error) {
        if (error.name === 'AbortError') return
        setState((previous) => ({ ...previous, error }))
        if (error.status !== 401 && error.status !== 404) timer = setTimeout(load, POLL_MS * 2)
      }
    }

    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [missionId])

  return state
}
