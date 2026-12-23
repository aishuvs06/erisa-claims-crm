import { useState, type ReactNode } from 'react'
import ClaimTable from './ClaimTable'
import { Loading, Problem } from './ui'
import { useClaims, type ClaimFilters } from './useClaims'

const PAGE = 50

/** A page of claims with Previous and Next. Give it a key that changes with the filters. */
export default function ClaimList({ filters, empty }: { filters: ClaimFilters; empty: ReactNode }) {
  const [offset, setOffset] = useState(0)
  const page = useClaims({ ...filters, limit: PAGE, offset })
  if (page.isPending) return <Loading />
  if (page.error) return <Problem error={page.error} />
  const { items, total } = page.data
  if (total === 0) return <div className="empty">{empty}</div>
  return (
    <>
      <ClaimTable claims={items} />
      {total > PAGE && (
        <div className="pager">
          <button disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Previous</button>
          <span>{offset + 1} to {Math.min(offset + PAGE, total)} of {total}</span>
          <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next</button>
        </div>
      )}
    </>
  )
}
