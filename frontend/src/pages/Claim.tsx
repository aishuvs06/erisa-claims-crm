import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, result, useMe, useOptions, type ClaimDetail } from '../api'
import ActivityForm from '../components/ActivityForm'
import AiBox from '../components/AiBox'
import History from '../components/History'
import StatusForm from '../components/StatusForm'
import { Deadline, Field, Loading, Problem, StatusTag } from '../components/ui'
import { useClaimChange } from '../components/useClaimChange'
import { date, money } from '../format'

export default function Claim() {
  const id = Number(useParams().id)
  const claim = useQuery({
    queryKey: ['claim', id],
    queryFn: () => result(api.GET('/api/claims/{claim_id}', { params: { path: { claim_id: id } } })),
  })
  if (claim.isPending) return <Loading />
  if (claim.error) return <><Problem error={claim.error} /><Link to="/claims">See all claims</Link></>
  return <Loaded key={id} claim={claim.data} />
}

function Loaded({ claim }: { claim: ClaimDetail }) {
  const client = useQueryClient()
  const summary = useMutation({
    mutationFn: () => result(api.POST('/api/claims/{claim_id}/summary', { params: { path: { claim_id: claim.id } } })),
    onSuccess: () => client.invalidateQueries({ queryKey: ['claim', claim.id] }),
  })
  const open = claim.status !== 'Paid' && claim.status !== 'Denied - Final'

  return (
    <>
      <div className="claim-head">
        <div>
          <h1>Claim {claim.claim_number} <StatusTag status={claim.status} /></h1>
          <p className="muted">
            {claim.hospital.name}, patient {claim.patient_ref ?? 'not given'}. Denied by{' '}
            {claim.payer?.name ?? 'an unknown payer'}{claim.denial_reason && `: ${claim.denial_reason.toLowerCase()}`}.
          </p>
        </div>
        <dl className="big">
          <div><dt>Still owed</dt><dd>{money(claim.balance_cents)}</dd></div>
          <div><dt>Appeal</dt><dd><Deadline claim={claim} /></dd></div>
        </dl>
      </div>

      {claim.flags.length > 0 && (
        <ul className="notice flags">{claim.flags.map((f) => <li key={f.code}>{f.message}</li>)}</ul>
      )}

      <div className="columns">
        <div>
          <section className="panel">
            <h2>Log your work</h2>
            <ActivityForm claim={claim} />
          </section>
          <AiBox
            title="Summary"
            intro="Get a short summary of this claim's history. Patient details are taken out before the text goes to the AI."
            saved={claim.summary}
            pending={summary.isPending}
            error={summary.error}
            onWrite={() => summary.mutate()}
          />
          <section>
            <h2>History</h2>
            <History claim={claim} />
          </section>
        </div>
        <aside>
          <section className="panel">
            <h2>Status</h2>
            <StatusForm claim={claim} />
          </section>
          <section>
            <h2>Plan</h2>
            <Plan claim={claim} open={open} />
          </section>
          <section>
            <h2>Payments</h2>
            {claim.payments.length === 0 && <p className="muted">No money has arrived yet.</p>}
            <table className="plain">
              <tbody>
                {claim.payments.map((p) => (
                  <tr key={p.id}>
                    <td>{date(p.payment_date)}<small>{p.reference ?? 'No reference'}</small></td>
                    <td className="num">{money(p.amount_cents)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr><td>Received</td><td className="num">{money(claim.paid_cents)}</td></tr>
                <tr><td>Expected</td><td className="num">{money(claim.expected_cents)}</td></tr>
              </tfoot>
            </table>
          </section>
          <section>
            <h2>Details</h2>
            <dl className="facts">
              <div><dt>Billed</dt><dd>{money(claim.billed_cents)}</dd></div>
              <div><dt>Date of service</dt><dd>{date(claim.date_of_service)}</dd></div>
              <div><dt>Denied</dt><dd>{date(claim.denial_date)}</dd></div>
              <div><dt>Letter received</dt><dd>{date(claim.denial_received_date)}</dd></div>
              {claim.appeal_filed_date && <div><dt>Appeal filed</dt><dd>{date(claim.appeal_filed_date)}</dd></div>}
              <div><dt>Versions from hospital</dt><dd>{claim.versions_received}</dd></div>
            </dl>
            <Corrections claim={claim} />
          </section>
        </aside>
      </div>
    </>
  )
}

type Edit = { next_follow_up?: string | null; assignee_id?: number | null; denial_received_date?: string; payer_id?: number }

function useEdit(claim: ClaimDetail) {
  return useClaimChange(claim.id, (body: Edit) =>
    result(api.PATCH('/api/claims/{claim_id}', { params: { path: { claim_id: claim.id } }, body })))
}

function Plan({ claim, open }: { claim: ClaimDetail; open: boolean }) {
  const options = useOptions().data
  const me = useMe().data
  const edit = useEdit(claim)
  return (
    <div className="stack">
      <Field label="Assigned to">
        <select value={claim.assignee?.id ?? ''} disabled={edit.isPending}
          onChange={(e) => edit.mutate({ assignee_id: Number(e.target.value) || null })}>
          <option value="">No one</option>
          {options?.users.map((u) => <option key={u.id} value={u.id}>{u.full_name}{u.id === me?.id && ' (you)'}</option>)}
        </select>
      </Field>
      {open && (
        <dl className="facts"><div><dt>Next follow-up</dt><dd>{claim.next_follow_up ? date(claim.next_follow_up) : 'None set'}</dd></div></dl>
      )}
      <Problem error={edit.error} />
    </div>
  )
}

/** For facts the hospital left out or got wrong, once someone has read the letter. */
function Corrections({ claim }: { claim: ClaimDetail }) {
  const options = useOptions().data
  const edit = useEdit(claim)
  const [received, setReceived] = useState(claim.denial_received_date ?? '')
  const needed = claim.deadline_basis !== 'received' || claim.flags.some((f) => f.code === 'dates_conflict')
  return (
    <details open={needed || !claim.payer}>
      <summary>Fix a wrong or missing detail</summary>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); edit.mutate({ denial_received_date: received }) }}>
        <Field label="Date the denial letter arrived" hint="This sets the appeal deadline: 180 days from this day.">
          <input type="date" required max={options?.today} min={claim.denial_date ?? undefined} value={received}
            onChange={(e) => setReceived(e.target.value)} />
        </Field>
        <button disabled={edit.isPending || !received || received === claim.denial_received_date}>Save date</button>
      </form>
      <Field label="Payer">
        <select value={claim.payer?.id ?? ''} disabled={edit.isPending}
          onChange={(e) => edit.mutate({ payer_id: Number(e.target.value) })}>
          {!claim.payer && <option value="">Choose the payer…</option>}
          {options?.payers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </Field>
      <Problem error={edit.error} />
    </details>
  )
}
