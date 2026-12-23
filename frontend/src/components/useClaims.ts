import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, result } from '../api'
import type { paths } from '../schema'

export type ClaimFilters = NonNullable<paths['/api/claims']['get']['parameters']['query']>

export function useClaims(filters: ClaimFilters) {
  return useQuery({
    queryKey: ['claims', filters],
    queryFn: () => result(api.GET('/api/claims', { params: { query: filters } })),
    placeholderData: keepPreviousData,
  })
}
