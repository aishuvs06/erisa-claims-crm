import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ClaimDetail } from '../api'

/** Save a change that returns the updated claim, then refresh the lists that show it. */
export function useClaimChange<T>(claimId: number, save: (input: T) => Promise<ClaimDetail>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: save,
    onSuccess: (claim) => {
      client.setQueryData(['claim', claimId], claim)
      client.invalidateQueries({ queryKey: ['claims'] })
      client.invalidateQueries({ queryKey: ['dashboard'] })
    },
    // Someone else may have changed it first: show what it is now.
    onError: () => client.invalidateQueries({ queryKey: ['claim', claimId] }),
  })
}
