import { statusOf } from '../labels.js'

export default function StatusBadge({ status }) {
  const { label, tone } = statusOf(status)
  return <span className={`badge badge--${tone}`}>{label}</span>
}
