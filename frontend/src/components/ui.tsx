import type { ReactNode } from 'react'
import type { ClaimRow, Status } from '../api'
import { date } from '../format'

export const Loading = () => <p className="muted" role="status">Loading…</p>

export function Problem({ error }: { error: Error | null }) {
  return error && <p className="problem" role="alert">{error.message}</p>
}

export function StatusTag({ status }: { status: Status }) {
  return <span className={`tag ${status.toLowerCase().replace(/[^a-z]+/g, '-')}`}>{status}</span>
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}

/** How much of the 180 days to file is gone, and how many days are left. */
export function Deadline({ claim }: { claim: ClaimRow }) {
  if (claim.status !== 'New') {
    const closed = claim.status === 'Paid' || claim.status === 'Denied - Final'
    return <span className="muted">{closed ? 'Closed' : 'Appeal filed'}</span>
  }
  if (claim.days_left == null) {
    return <div className="deadline urgent"><b>Deadline unknown</b><small>Find the denial letter</small></div>
  }
  const left = claim.days_left
  const level = left < 0 ? 'gone' : left <= 30 ? 'urgent' : left <= 60 ? 'soon' : 'fine'
  const words =
    left < 0 ? `${-left} ${left === -1 ? 'day' : 'days'} late`
    : left === 0 ? 'Last day to file'
    : `${left} ${left === 1 ? 'day' : 'days'} to file`
  return (
    <div className={`deadline ${level}`}>
      <b>{words}</b>
      <span className="window" aria-hidden="true">
        <span style={{ width: `${Math.min(100, Math.max(0, ((180 - left) / 180) * 100))}%` }} />
      </span>
      <small>
        {date(claim.appeal_deadline)}{claim.deadline_basis === 'denial' && ', estimated'}
      </small>
    </div>
  )
}
