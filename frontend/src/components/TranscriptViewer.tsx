import { useMemo, useState } from 'react'
import { fmtTs, type Segment } from '../api'

interface Props { segments: Segment[]; videoId: string | null }

export function TranscriptViewer({ segments, videoId }: Props) {
  const [query, setQuery] = useState('')
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return q ? segments.filter((s) => s.text.toLowerCase().includes(q)) : segments
  }, [segments, query])

  return (
    <section className="card flex min-h-0 flex-col" aria-label="Transcript">
      <header className="flex items-center gap-3 border-b border-line p-3">
        <h2 className="text-sm font-semibold">Transcript</h2>
        <span className="text-xs text-muted">{filtered.length} / {segments.length} lines</span>
        <input className="field ml-auto max-w-56 py-1" placeholder="Search…" value={query}
          onChange={(e) => setQuery(e.target.value)} aria-label="Search transcript" />
      </header>
      <ol className="min-h-0 flex-1 overflow-y-auto p-2 text-sm leading-relaxed">
        {filtered.map((seg, i) => (
          <li key={`${seg.start}-${i}`} className="flex gap-3 rounded-md px-2 py-1 hover:bg-surface-2">
            {videoId ? (
              <a className="shrink-0 font-mono text-xs leading-6 text-accent-2 hover:underline"
                href={`https://youtu.be/${videoId}?t=${Math.floor(seg.start)}`} target="_blank" rel="noreferrer">
                {fmtTs(seg.start)}
              </a>
            ) : (
              <span className="shrink-0 font-mono text-xs leading-6 text-accent-2">{fmtTs(seg.start)}</span>
            )}
            <span>{seg.text}</span>
          </li>
        ))}
        {filtered.length === 0 && <li className="p-4 text-center text-muted">No matching lines.</li>}
      </ol>
    </section>
  )
}
