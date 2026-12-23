import { useDeferredValue, useState } from 'react'
import { useOptions, type Status } from '../api'
import ClaimList from '../components/ClaimList'
import type { ClaimFilters } from '../components/useClaims'

export default function AllClaims() {
  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState<ClaimFilters>({ view: 'all' })
  const options = useOptions().data
  const wanted = useDeferredValue(search.trim())
  const filters: ClaimFilters = { ...picked, ...(wanted && { search: wanted }) }
  const pick = (change: ClaimFilters) => setPicked({ ...picked, ...change })

  return (
    <>
      <h1>All claims</h1>
      <div className="filters">
        <input
          type="search"
          aria-label="Search claims"
          placeholder="Claim number, patient, hospital or payer"
          maxLength={100}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select aria-label="Status" value={picked.status ?? ''}
          onChange={(e) => pick({ status: (e.target.value || undefined) as Status | undefined })}>
          <option value="">Any status</option>
          {options?.statuses.map((s) => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Hospital" value={picked.hospital_id ?? ''}
          onChange={(e) => pick({ hospital_id: e.target.value || undefined })}>
          <option value="">Any hospital</option>
          {options?.hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
        <select aria-label="Payer" value={picked.payer_id ?? ''}
          onChange={(e) => pick({ payer_id: Number(e.target.value) || undefined })}>
          <option value="">Any payer</option>
          {options?.payers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </div>
      <ClaimList
        key={JSON.stringify(filters)}
        filters={filters}
        empty={<p>No claims match. Try fewer filters or part of the claim number.</p>}
      />
    </>
  )
}
