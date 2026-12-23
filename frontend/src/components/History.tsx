import { useState } from 'react'
import type { Activity, ClaimDetail, StatusChange } from '../api'
import { date, moment, money } from '../format'
import ActivityForm from './ActivityForm'

type Item = { key: string; day: string; order: number; content: React.ReactNode }

const localDay = (stamp: string) => new Date(stamp).toLocaleDateString('en-CA') // YYYY-MM-DD

/** Entries, status changes and payments together, newest first. */
export default function History({ claim }: { claim: ClaimDetail }) {
  const items: Item[] = [
    ...claim.activities.map((a) => ({
      key: `a${a.id}`, day: a.activity_date, order: Date.parse(a.created_at) + a.id,
      content: <Entry claim={claim} entry={a} />,
    })),
    ...claim.status_changes.map((c) => ({
      key: `s${c.id}`, day: localDay(c.changed_at), order: Date.parse(c.changed_at) + c.id,
      content: <Change change={c} />,
    })),
    ...claim.payments.map((p) => ({
      key: `p${p.id}`, day: p.payment_date, order: p.id,
      content: <p><b>{p.amount_cents < 0 ? 'Payer took back' : 'Payment received'}: {money(Math.abs(p.amount_cents))}</b></p>,
    })),
  ].sort((a, b) => b.day.localeCompare(a.day) || b.order - a.order)

  return (
    <ol className="history">
      {items.map((item) => (
        <li key={item.key}>
          <time dateTime={item.day}>{date(item.day)}</time>
          <div>{item.content}</div>
        </li>
      ))}
    </ol>
  )
}

function Change({ change: c }: { change: StatusChange }) {
  const who = c.changed_by ?? (c.source === 'file' ? 'Hospital file' : 'Automatic')
  return (
    <>
      <p><b>{c.from_status ? `${c.from_status} changed to ${c.to_status}` : `Received as ${c.to_status}`}</b></p>
      {c.reason && <p>{c.reason}</p>}
      <small>{who}</small>
    </>
  )
}

function Entry({ claim, entry }: { claim: ClaimDetail; entry: Activity }) {
  const [editing, setEditing] = useState(false)
  if (editing) return <ActivityForm claim={claim} entry={entry} onDone={() => setEditing(false)} />
  return (
    <>
      <p className="note">{entry.note}</p>
      <small>
        {entry.type} by {entry.author}
        {entry.can_edit && <button className="link" onClick={() => setEditing(true)}>Correct this</button>}
      </small>
      {entry.revisions.length > 0 && (
        <details>
          <summary>Corrected</summary>
          {entry.revisions.map((r) => (
            <p key={r.edited_at}>
              <s>{r.note}</s>
              <small>{r.type}, {date(r.activity_date)}. Changed by {r.edited_by}, {moment(r.edited_at)}</small>
            </p>
          ))}
        </details>
      )}
    </>
  )
}
