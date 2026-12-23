import type { AiText } from '../api'
import { moment } from '../format'
import { Problem } from './ui'

/** AI text is shown as plain text, with any warnings above it. */
export default function AiBox({ title, intro, saved, pending, error, onWrite }: {
  title: string
  intro: string
  saved: AiText | null | undefined
  pending: boolean
  error: Error | null
  onWrite: () => void
}) {
  return (
    <section className="ai">
      <div className="title-row">
        <h2>{title}</h2>
        <button onClick={onWrite} disabled={pending}>
          {pending ? 'Writing…' : saved ? 'Write it again' : 'Write it'}
        </button>
      </div>
      <Problem error={error} />
      {saved ? (
        <>
          {saved.out_of_date && <p className="notice">Something changed since this was written. Write it again to catch up.</p>}
          {saved.warnings.map((w) => <p className="notice" key={w}>{w}</p>)}
          <p className="ai-text">{saved.text}</p>
          <small>Written by AI ({saved.model}) on {moment(saved.created_at)}. It can be wrong; the record on this page is what counts.</small>
        </>
      ) : (
        <p className="muted">{intro}</p>
      )}
    </section>
  )
}
