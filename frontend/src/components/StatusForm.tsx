import { useState } from 'react'
import { api, result, useOptions, type ClaimDetail, type Status } from '../api'
import { useClaimChange } from './useClaimChange'
import { Field, Problem } from './ui'

const CLOSED: Status[] = ['Paid', 'Denied - Final']

export default function StatusForm({ claim }: { claim: ClaimDetail }) {
  const today = useOptions().data?.today ?? ''
  const [to, setTo] = useState<Status | ''>('')
  const [reason, setReason] = useState('')
  const [filed, setFiled] = useState('')
  const save = useClaimChange(claim.id, (status: Status) =>
    result(api.POST('/api/claims/{claim_id}/status', {
      params: { path: { claim_id: claim.id } },
      body: {
        from_status: claim.status,
        to_status: status,
        reason: reason || null,
        appeal_filed_date: status === 'Appealed' ? filed || claim.appeal_filed_date || today : null,
      },
    })),
  )
  const next = claim.next_statuses.find((n) => n.status === to)
  const reopening = CLOSED.includes(claim.status)

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        if (to) save.mutate(to, { onSuccess: () => { setTo(''); setReason(''); setFiled('') } })
      }}
    >
      <Field label={reopening ? 'Reopen as' : 'Change status to'}>
        <select value={to} onChange={(e) => { setTo(e.target.value as Status); save.reset() }}>
          <option value="">Choose…</option>
          {claim.next_statuses.map((n) => <option key={n.status}>{n.status}</option>)}
        </select>
      </Field>
      {to === 'Appealed' && (
        <Field label="Appeal filed on">
          <input type="date" required max={today} min={claim.denial_date ?? undefined}
            value={filed || claim.appeal_filed_date || today} onChange={(e) => setFiled(e.target.value)} />
        </Field>
      )}
      {to === 'Paid' && claim.balance_cents > 0 && (
        <p className="notice">A claim turns to Paid by itself when the payer's money is imported. If a rep only said it was paid, log the call instead.</p>
      )}
      {next && (
        <>
          <Field label={next.reason_required ? (reopening ? 'Why are you reopening it?' : 'Why?') : 'Reason (optional)'}>
            <textarea rows={2} maxLength={2000} required={next.reason_required} value={reason}
              onChange={(e) => setReason(e.target.value)} />
          </Field>
          <button disabled={save.isPending}>{reopening ? 'Reopen claim' : 'Change status'}</button>
        </>
      )}
      <Problem error={save.error} />
    </form>
  )
}
