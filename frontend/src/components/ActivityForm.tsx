import { useState } from 'react'
import { api, result, useOptions, type Activity, type ClaimDetail } from '../api'
import { addDays } from '../format'
import { useClaimChange } from './useClaimChange'
import { Field, Problem } from './ui'

const TYPES: Activity['type'][] = ['Call', 'Email', 'Chat', 'Note']
const LATER: [string, number][] = [['In 1 week', 7], ['In 2 weeks', 14], ['In 30 days', 30]]

/** Logs new work, or corrects an entry when one is given. */
export default function ActivityForm({ claim, entry, onDone }: {
  claim: ClaimDetail
  entry?: Activity
  onDone?: () => void
}) {
  const today = useOptions().data?.today ?? ''
  const [type, setType] = useState<Activity['type']>(entry?.type ?? 'Call')
  const [day, setDay] = useState(entry?.activity_date ?? '')
  const [note, setNote] = useState(entry?.note ?? '')
  const [followUp, setFollowUp] = useState('')
  const open = claim.status !== 'Paid' && claim.status !== 'Denied - Final'

  const save = useClaimChange(claim.id, () => {
    const body = { type, activity_date: day || today, note }
    return entry
      ? result(api.PUT('/api/activities/{activity_id}', { params: { path: { activity_id: entry.id } }, body }))
      : result(api.POST('/api/claims/{claim_id}/activities', {
          params: { path: { claim_id: claim.id } },
          body: { ...body, next_follow_up: followUp || null },
        }))
  })

  function submit() {
    save.mutate(undefined, {
      onSuccess: () => { if (!entry) { setNote(''); setDay(''); setFollowUp('') } onDone?.() },
    })
  }

  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); submit() }}>
      <div className="row">
        <fieldset className="choices">
          <legend className="sr">Kind of work</legend>
          {TYPES.map((t) => (
            <button type="button" key={t} aria-pressed={type === t} onClick={() => setType(t)}>{t}</button>
          ))}
        </fieldset>
        <Field label="Date">
          <input type="date" required max={today} value={day || today} onChange={(e) => setDay(e.target.value)} />
        </Field>
      </div>
      <Field label="What happened?">
        <textarea required rows={3} maxLength={5000} value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="Who you spoke to, what they said, and any reference number" />
      </Field>
      {!entry && open && (
        <div className="row">
          <Field label="Next follow-up">
            <input type="date" min={today} value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
          </Field>
          <div className="choices" role="group" aria-label="Quick follow-up dates">
            {LATER.map(([label, days]) => (
              <button type="button" key={days} aria-pressed={followUp === addDays(today || '2000-01-01', days)}
                onClick={() => setFollowUp(addDays(today, days))}>{label}</button>
            ))}
          </div>
        </div>
      )}
      <Problem error={save.error} />
      <div className="row">
        <button className="primary" disabled={save.isPending}>{entry ? 'Save correction' : 'Log work'}</button>
        {entry && <button type="button" className="quiet" onClick={onDone}>Cancel</button>}
      </div>
    </form>
  )
}
