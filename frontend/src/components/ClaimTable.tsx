import { useNavigate, Link } from 'react-router'
import type { ClaimRow } from '../api'
import { date, money, plural } from '../format'
import { Deadline, StatusTag } from './ui'

export default function ClaimTable({ claims }: { claims: ClaimRow[] }) {
  const navigate = useNavigate()
  return (
    <div className="table-wrap">
      <table className="claims">
        <thead>
          <tr>
            <th>Appeal deadline</th>
            <th>Claim</th>
            <th>Payer</th>
            <th>Status</th>
            <th>Follow up</th>
            <th className="num">Still owed</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((c) => (
            <tr key={c.id} onClick={() => navigate(`/claims/${c.id}`)}>
              <td><Deadline claim={c} /></td>
              <td>
                <Link to={`/claims/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.claim_number}</Link>
                <small>{c.hospital.name}</small>
              </td>
              <td>
                {c.payer?.name ?? <i>Payer missing</i>}
                <small>{c.denial_reason}</small>
              </td>
              <td>
                <StatusTag status={c.status} />
                <small>{c.assignee ? c.assignee.full_name : 'No one assigned'}</small>
              </td>
              <td>
                {c.next_follow_up ? date(c.next_follow_up) : 'None set'}
                {c.flags.length > 0 && (
                  <small className="flagged" title={c.flags.map((f) => f.message).join('\n')}>
                    {plural(c.flags.length, 'thing')} to check
                  </small>
                )}
              </td>
              <td className="num">
                <b>{money(c.balance_cents)}</b>
                {c.paid_cents !== 0 && <small>{money(c.paid_cents)} received</small>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
