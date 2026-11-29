import { isActive, type Task } from '../api'

interface Props {
  tasks: Task[]
  selectedId: string | null
  onSelect: (id: string) => void
  onDelete: (id: string) => void
}

const DOT: Record<Task['status'], string> = {
  queued: 'bg-muted',
  running: 'bg-accent-2 animate-pulse',
  completed: 'bg-success',
  failed: 'bg-danger',
  cancelled: 'bg-surface-3',
}

const label = (t: Task) => t.title || t.video_id || t.source.split(/[/\\]/).pop() || 'Untitled'

export function TaskList({ tasks, selectedId, onSelect, onDelete }: Props) {
  if (tasks.length === 0) {
    return <p className="p-4 text-sm text-muted">No transcripts yet.</p>
  }
  return (
    <ul className="space-y-1 p-2" aria-label="Transcripts">
      {tasks.map((t) => (
        <li key={t.task_id} className="group relative">
          <button
            onClick={() => onSelect(t.task_id)}
            aria-current={t.task_id === selectedId}
            className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 pr-9 text-left text-sm transition ${
              t.task_id === selectedId ? 'bg-surface-3 text-ink' : 'text-muted hover:bg-surface-2 hover:text-ink'}`}
          >
            <span className={`h-2 w-2 shrink-0 rounded-full ${DOT[t.status]}`} aria-hidden />
            <span className="truncate">{label(t)}</span>
            {isActive(t) && <span className="ml-auto text-xs tabular-nums">{Math.round(t.progress)}%</span>}
          </button>
          <button
            onClick={() => onDelete(t.task_id)}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded px-1.5 text-muted opacity-0 transition hover:text-danger focus:opacity-100 group-hover:opacity-100"
            aria-label={`Remove ${label(t)}`}
            title="Remove"
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  )
}
