import { QueryClient, useQuery } from '@tanstack/react-query'
import createClient, { type Middleware } from 'openapi-fetch'
import type { components, paths } from './schema'

type Schemas = components['schemas']
export type ClaimRow = Schemas['ClaimRow']
export type ClaimDetail = Schemas['ClaimDetail']
export type Activity = Schemas['ActivityOut']
export type StatusChange = Schemas['StatusChangeOut']
export type Status = Schemas['Status']
export type AiText = Schemas['AiOut']
export type ImportDetail = Schemas['ImportDetail']
export type Issue = Schemas['IssueOut']
export type WaitingPayment = Schemas['WaitingPayment']
export type Dashboard = Schemas['DashboardOut']
export type Period = Dashboard['period']

export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 15_000, retry: 1 } },
})

/** Every failure becomes an Error whose message can be shown as it is. */
const failures: Middleware = {
  async onResponse({ response, request }) {
    if (response.ok) return
    const signingIn = request.method === 'POST' && request.url.endsWith('/api/session')
    if (response.status === 401 && !signingIn) {
      queryClient.setQueryData(['me'], null)
    }
    const body = await response.json().catch(() => null)
    if (typeof body?.detail === 'string') throw new Error(body.detail)
    if (response.status === 422) throw new Error('Something in the form is missing or not valid.')
    throw new Error('Something went wrong on our side. Try again in a moment.')
  },
  onError() {
    return new Error("Can't reach the server. Check your connection and try again.")
  },
}

export const api = createClient<paths>({ headers: { 'X-Requested-With': 'claims-crm' } })
api.use(failures)

/** Requests throw on failure (above), so data is always there. */
export async function result<T>(request: Promise<{ data?: T }>): Promise<T> {
  return (await request).data as T
}

export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: () => result(api.GET('/api/session')).catch(() => null),
    staleTime: Infinity,
  })
}

export function useOptions() {
  return useQuery({
    queryKey: ['options'],
    queryFn: () => result(api.GET('/api/options')),
    staleTime: 5 * 60_000,
  })
}
