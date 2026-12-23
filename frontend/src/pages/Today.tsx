import { useState } from 'react'
import { Link } from 'react-router'
import { useOptions } from '../api'
import ClaimList from '../components/ClaimList'
import { useClaims } from '../components/useClaims'
import { plural, toDate } from '../format'

type Whose = 'everyone' | 'mine' | 'unassigned'
const WHOSE: [Whose, string][] = [['everyone', 'Everyone'], ['mine', 'Mine'], ['unassigned', 'Not assigned']]

export default function Today() {
  const [whose, setWhose] = useState<Whose>('everyone')
  const options = useOptions()
  const counts = useClaims({ view: 'today', whose, limit: 1 }).data?.counts
  const day = options.data && toDate(options.data.today)
    .toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })

  return (
    <>
      <div className="title-row">
        <div>
          <h1>{counts ? `${plural(counts.today, 'claim')} to work today` : 'Claims to work today'}</h1>
          <p className="muted">
            {day && `${day}. `}Start at the top: appeals that run out soonest, then the most money still owed.
          </p>
        </div>
        <div className="choices" role="group" aria-label="Whose claims">
          {WHOSE.map(([value, label]) => (
            <button key={value} aria-pressed={whose === value} onClick={() => setWhose(value)}>{label}</button>
          ))}
        </div>
      </div>
      <ClaimList
        key={whose}
        filters={{ view: 'today', whose }}
        empty={
          <>
            <p>Nothing is due today.</p>
            <p>
              <Link to="/claims">See all claims</Link> or <Link to="/import">import a hospital's files</Link>.
            </p>
          </>
        }
      />
      {!!counts?.expired && (
        <section>
          <h2>{plural(counts.expired, 'claim')} past the appeal deadline</h2>
          <p className="muted">
            No appeal is on record. Check the dates against the denial letter first: some of them don't add up.
            If the date is right, close the claim as a final denial.
          </p>
          <ClaimList key={whose} filters={{ view: 'expired', whose }} empty={null} />
        </section>
      )}
    </>
  )
}
