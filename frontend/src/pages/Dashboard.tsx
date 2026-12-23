import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, result, type Dashboard as Data, type Period } from '../api'
import AiBox from '../components/AiBox'
import { Loading, Problem } from '../components/ui'
import { money, month, plural, roundMoney } from '../format'

const PERIODS: [Period, string][] = [
  ['this_month', 'This month'],
  ['last_month', 'Last month'],
  ['last_12_months', 'Last 12 months'],
  ['all_time', 'All time'],
]

export default function Dashboard() {
  const client = useQueryClient()
  const [period, setPeriod] = useState<Period>('all_time')
  const params = { params: { query: { period } } }
  const query = useQuery({
    queryKey: ['dashboard', period],
    queryFn: () => result(api.GET('/api/dashboard', params)),
    placeholderData: keepPreviousData,
  })
  const narrative = useQuery({
    queryKey: ['dashboard', 'narrative', period],
    queryFn: () => result(api.GET('/api/dashboard/narrative', params)),
  })
  const write = useMutation({
    mutationFn: () => result(api.POST('/api/dashboard/narrative', params)),
    onSuccess: () => client.invalidateQueries({ queryKey: ['dashboard', 'narrative'] }),
  })
  if (query.isPending) return <Loading />
  if (query.error) return <Problem error={query.error} />
  const data = query.data

  return (
    <>
      <h1>Money recovered</h1>
      <p className="lead">
        <b>{money(data.this_month_cents)}</b> so far in {month(data.today)}. Last month: {money(data.last_month_cents)}.
        In all: {money(data.all_time_cents)}.
      </p>
      <p className="muted">
        {money(data.still_owed_cents)} is still owed on open claims.
        {data.past_deadline_cents > 0 &&
          ` Another ${money(data.past_deadline_cents)} is on claims past the appeal deadline with no appeal filed.`}
      </p>
      {data.unmatched_count > 0 && (
        <p className="notice">
          {plural(data.unmatched_count, 'payment')} worth {money(data.unmatched_cents)}{' '}
          {data.unmatched_count === 1 ? 'has' : 'have'} no matching claim and {data.unmatched_count === 1 ? "isn't" : "aren't"}{' '}
          counted here. <Link to="/import">Sort it out</Link>
        </p>
      )}

      <section>
        <h2>By month</h2>
        <Months data={data.by_month} />
      </section>

      <section>
        <div className="title-row">
          <h2>By hospital and payer</h2>
          <div className="choices" role="group" aria-label="Period">
            {PERIODS.map(([value, label]) => (
              <button key={value} aria-pressed={period === value} onClick={() => setPeriod(value)}>{label}</button>
            ))}
          </div>
        </div>
        {data.by_hospital.length === 0 ? (
          <p className="empty">No payments arrived in this period.</p>
        ) : (
          <div className="halves">
            <Breakdown title="Hospital" rows={data.by_hospital} total={data.period_cents} />
            <Breakdown title="Payer" rows={data.by_payer} total={data.period_cents} />
          </div>
        )}
      </section>

      <AiBox
        title="In words"
        intro="Get a short written update you can share. Only the totals on this page go to the AI."
        saved={narrative.data}
        pending={write.isPending}
        error={write.error}
        onWrite={() => write.mutate()}
      />
    </>
  )
}

function Months({ data }: { data: Data['by_month'] }) {
  return (
    <>
      <div className="chart" aria-hidden="true">
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={data} margin={{ top: 24, right: 0, left: 0, bottom: 0 }} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis dataKey="month" tickFormatter={(m) => month(m, 'short')} tickLine={false} axisLine={false} minTickGap={12} />
            <YAxis width={72} tickFormatter={roundMoney} tickLine={false} axisLine={false} />
            <Tooltip cursor={{ fill: 'var(--wash)' }} formatter={(v) => [money(Number(v)), 'Recovered']}
              labelFormatter={(m) => month(String(m))} />
            <Bar dataKey="cents" fill="var(--money)" radius={[4, 4, 0, 0]} maxBarSize={44} isAnimationActive={false}>
              <LabelList dataKey="cents" position="top" formatter={(v) => (v ? roundMoney(Number(v)) : '')} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details>
        <summary>See as a table</summary>
        <table className="plain">
          <tbody>
            {data.map((m) => <tr key={m.month}><td>{month(m.month)}</td><td className="num">{money(m.cents)}</td></tr>)}
          </tbody>
        </table>
      </details>
    </>
  )
}

function Breakdown({ title, rows, total }: { title: string; rows: Data['by_payer']; total: number }) {
  const largest = Math.max(...rows.map((r) => r.cents), 1)
  return (
    <table className="breakdown">
      <thead><tr><th>{title}</th><th className="num">Recovered</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.name}>
            <td>{r.name}<span className="bar" style={{ width: `${Math.max(0, (r.cents / largest) * 100)}%` }} /></td>
            <td className="num">{money(r.cents)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot><tr><td>Total</td><td className="num">{money(total)}</td></tr></tfoot>
    </table>
  )
}
