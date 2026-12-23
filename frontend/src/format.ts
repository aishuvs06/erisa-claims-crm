const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const wholeDollars = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})

export const money = (cents: number | null | undefined) =>
  cents == null ? 'Not given' : dollars.format(cents / 100)

export const roundMoney = (cents: number) => wholeDollars.format(cents / 100)

/** Business dates have no time zone, so build them from their parts. */
export function toDate(day: string) {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export const date = (day: string | null | undefined) =>
  day
    ? toDate(day).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
    : 'Not known'

export const month = (day: string, style: 'short' | 'long' = 'long') =>
  toDate(day).toLocaleDateString('en-US', { month: style, year: 'numeric' })

export const moment = (stamp: string) =>
  new Date(stamp).toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })

export function addDays(day: string, days: number) {
  const d = toDate(day)
  d.setDate(d.getDate() + days)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
