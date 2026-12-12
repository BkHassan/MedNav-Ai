import { expect, test } from 'vitest'
import {
  MISSION_STATUSES,
  ROLES,
  STEP_STATUSES,
  STEP_TYPES,
  formatDateTime,
  reasonOf,
  statusOf,
} from '../../frontend/src/labels.js'
import schema from '../../contracts/contract-a/schema.json'

const values = (name) => schema.$defs[name].enum.filter((value) => value !== null)

test('every code of contract A has a French label', () => {
  expect(Object.keys(MISSION_STATUSES).sort()).toEqual(values('MissionStatus').sort())
  expect(Object.keys(STEP_TYPES).sort()).toEqual(values('StepType').sort())
  expect(Object.keys(STEP_STATUSES).sort()).toEqual(values('StepStatus').sort())
  expect(Object.keys(ROLES).sort()).toEqual(values('Role').sort())
})

test('the history status list is in the order of the lifecycle (CdC 6.3)', () => {
  expect(Object.keys(MISSION_STATUSES)).toEqual(values('MissionStatus'))
})

test('an unknown code is shown as it is, not hidden', () => {
  expect(reasonOf('NEW_REASON')).toBe('NEW_REASON')
  expect(reasonOf(null)).toBeNull()
  expect(statusOf('NEW_STATUS')).toEqual({ label: 'NEW_STATUS', tone: 'neutral' })
})

test('UTC dates are shown in the local time zone', () => {
  const iso = '2026-12-06T09:30:00+00:00'
  const local = new Date(iso)
  const hour = String(local.getHours()).padStart(2, '0')
  expect(formatDateTime(iso)).toContain(`${hour}:30`)
  expect(formatDateTime(null)).toBe('—')
})
