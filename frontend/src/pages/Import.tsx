import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { api, result, type ImportDetail, type Issue, type WaitingPayment } from '../api'
import { Field, Loading, Problem } from '../components/ui'
import { date, moment, money, plural } from '../format'

export default function Import() {
  const client = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [shown, setShown] = useState<number | null>(null)

  const history = useQuery({ queryKey: ['imports'], queryFn: () => result(api.GET('/api/imports')) })
  const report = useQuery({
    queryKey: ['import', shown],
    enabled: shown !== null,
    queryFn: () => result(api.GET('/api/imports/{batch_id}', { params: { path: { batch_id: shown! } } })),
  })
  const upload = useMutation({
    mutationFn: (files: File[]) =>
      result(api.POST('/api/imports', {
        body: { files: [] },
        bodySerializer: () => {
          const form = new FormData()
          files.forEach((f) => form.append('files', f))
          return form
        },
      })),
    onSuccess: (done) => {
      client.setQueryData(['import', done.id], done)
      setShown(done.id)
      for (const key of ['imports', 'claims', 'claim', 'dashboard', 'options', 'unmatched']) {
        client.invalidateQueries({ queryKey: [key] })
      }
    },
  })
  const send = (list: FileList | null) => { if (list?.length) upload.mutate(Array.from(list)) }

  return (
    <>
      <h1>Import files</h1>
      <div
        className={`drop ${dragging ? 'over' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); send(e.dataTransfer.files) }}
      >
        <p>Drop the hospital's CSV files here: accounts, claims, payments and activities, in any order.</p>
        <button className="primary" disabled={upload.isPending} onClick={() => input.current?.click()}>
          {upload.isPending ? 'Importing…' : 'Choose files'}
        </button>
        <input ref={input} type="file" accept=".csv,text/csv" multiple hidden aria-label="CSV files"
          onChange={(e) => { send(e.target.files); e.target.value = '' }} />
        <small>Sending the same file twice is safe. Nothing is counted twice.</small>
      </div>
      <Problem error={upload.error} />
      {shown !== null && (report.data ? <Report batch={report.data} /> : <Loading />)}
      <Waiting />
      <section>
        <h2>Past imports</h2>
        {history.data?.length === 0 && <p className="muted">Nothing has been imported yet.</p>}
        <table className="plain">
          <tbody>
            {history.data?.map((b) => (
              <tr key={b.id}>
                <td>{moment(b.created_at)}<small>{b.imported_by}</small></td>
                <td>{b.files.map((f) => f.name).join(', ')}</td>
                <td><button className="link" onClick={() => setShown(b.id)}>See report</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  )
}

const GROUPS: [Issue['severity'], string][] = [
  ['error', 'Not imported: ask the hospital to fix these rows'],
  ['review', 'Imported, but someone should check'],
  ['info', 'Handled for you'],
]

function Report({ batch }: { batch: ImportDetail }) {
  return (
    <section className="panel" aria-live="polite">
      <h2>Report for {moment(batch.created_at)}</h2>
      <table className="plain">
        <tbody>
          {batch.files.map((f) => (
            <tr key={f.name}>
              <td><b>{f.name}</b><small>{plural(f.rows, 'row')} of {f.kind}</small></td>
              <td>{Object.entries(f.counts).map(([what, n]) => `${n} ${what}`).join(', ')}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {GROUPS.map(([severity, title]) => {
        const issues = batch.issues.filter((i) => i.severity === severity)
        return issues.length > 0 && (
          <details key={severity} open={severity !== 'info'}>
            <summary>{title} ({issues.length})</summary>
            <ul className="issues">
              {issues.map((i) => (
                <li key={i.id}>
                  {i.message} {i.claim_id && <Link to={`/claims/${i.claim_id}`}>Open claim</Link>}
                  <small>{i.file}{i.row && `, row ${i.row}`}</small>
                </li>
              ))}
            </ul>
          </details>
        )
      })}
    </section>
  )
}

function Waiting() {
  const waiting = useQuery({
    queryKey: ['unmatched'],
    queryFn: () => result(api.GET('/api/payments/unmatched')),
  })
  if (!waiting.data?.length) return null
  return (
    <section id="waiting">
      <h2>Payments waiting for a claim</h2>
      <p className="muted">
        We have no claim with this number at this hospital. If the claim arrives in a later file, the payment is
        matched by itself. Until then it isn't counted as recovered.
      </p>
      {waiting.data.map((p) => <WaitingRow key={p.id} payment={p} />)}
    </section>
  )
}

function WaitingRow({ payment }: { payment: WaitingPayment }) {
  const client = useQueryClient()
  const [claimId, setClaimId] = useState(0)
  const [reason, setReason] = useState('')
  const match = useMutation({
    mutationFn: () => result(api.POST('/api/payments/{payment_id}/match', {
      params: { path: { payment_id: payment.id } }, body: { claim_id: claimId, reason },
    })),
    onSuccess: () => client.invalidateQueries(),
  })
  return (
    <div className="panel">
      <p>
        <b>{money(payment.amount_cents)}</b> on {date(payment.payment_date)} for claim {payment.claim_number} at{' '}
        {payment.hospital.name}
        <small>{payment.reference ?? 'No reference'}</small>
      </p>
      {payment.candidates.length > 0 && (
        <details>
          <summary>The hospital on this payment is wrong</summary>
          <form className="stack" onSubmit={(e) => { e.preventDefault(); match.mutate() }}>
            <Field label="It belongs to">
              <select required value={claimId || ''} onChange={(e) => setClaimId(Number(e.target.value))}>
                <option value="">Choose…</option>
                {payment.candidates.map((c) => (
                  <option key={c.claim_id} value={c.claim_id}>
                    {c.hospital}, claim {c.claim_number} ({money(c.balance_cents)} owed)
                  </option>
                ))}
              </select>
            </Field>
            <Field label="How do you know?">
              <input required maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <button disabled={match.isPending}>Match payment</button>
            <Problem error={match.error} />
          </form>
        </details>
      )}
    </div>
  )
}
