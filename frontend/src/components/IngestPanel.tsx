import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { api, type Task } from '../api'

const ACCEPT = '.mp3,.m4a,.wav,.flac,.ogg,.opus,.webm,.mp4,.mkv,.mov,.aac,.vtt,.srt'

export function IngestPanel({ onCreated }: { onCreated: (task: Task) => void }) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  async function run(action: () => Promise<Task>) {
    setBusy(true)
    setError(null)
    try {
      onCreated(await action())
      setUrl('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const submitUrl = (e: FormEvent) => {
    e.preventDefault()
    if (url.trim()) void run(() => api.ingestUrl(url.trim()))
  }

  const sendFile = (file: File | undefined) => {
    if (file) void run(() => api.ingestFile(file))
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    sendFile(e.dataTransfer.files[0])
  }

  return (
    <section
      className={`card p-4 transition ${dragging ? 'border-accent-2 bg-surface-2' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      aria-label="Add a video"
    >
      <form onSubmit={submitUrl} className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="ingest-url" className="sr-only">Video URL</label>
        <input
          id="ingest-url"
          className="field flex-1"
          placeholder="Paste a YouTube link or video URL…"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          disabled={busy}
          autoComplete="off"
        />
        <div className="flex gap-2">
          <button type="submit" className="btn-primary flex-1 sm:flex-none" disabled={busy || !url.trim()}>
            {busy ? 'Adding…' : 'Transcribe'}
          </button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => fileRef.current?.click()}>
            Upload file
          </button>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => { sendFile(e.target.files?.[0]); e.target.value = '' }}
        />
      </form>
      <p className="mt-2 text-xs text-muted">
        Or drop an audio/video file or a .vtt/.srt caption file here. Captions are used first; WhisperX only runs
        when none exist.
      </p>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
    </section>
  )
}
