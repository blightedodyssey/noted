import { useState } from 'react'
import { api, isActive, type Task } from '../api'

const STATUS_STYLE: Record<Task['status'], string> = {
  queued: 'text-muted',
  running: 'text-accent-2',
  completed: 'text-success',
  failed: 'text-danger',
  cancelled: 'text-muted',
}

export function TaskProgress({ task, onChange }: { task: Task; onChange: (t: Task) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const active = isActive(task)

  async function act(fn: () => Promise<Task>) {
    setBusy(true)
    setError(null)
    try { onChange(await fn()) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span>
          <span className={`font-semibold uppercase tracking-wide ${STATUS_STYLE[task.status]}`}>{task.status}</span>
          {task.stage && task.stage !== task.status && <span className="text-muted"> · {task.stage}</span>}
          {task.tier && task.status === 'completed' && <span className="text-muted"> · via {task.tier}</span>}
        </span>
        {active && (
          <button className="btn-danger py-1" disabled={busy || task.stage === 'cancelling'}
            onClick={() => void act(() => api.cancel(task.task_id))}>
            {task.stage === 'cancelling' ? 'Cancelling…' : 'Cancel'}
          </button>
        )}
        {(task.status === 'failed' || task.status === 'cancelled') && (
          <button className="btn-ghost py-1" disabled={busy} onClick={() => void act(() => api.retry(task.task_id))}>
            Retry
          </button>
        )}
      </div>
      {active && (
        <div className="h-2 overflow-hidden rounded-full bg-surface-3" role="progressbar"
          aria-valuenow={task.progress} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full bg-accent transition-[width] duration-500"
            style={{ width: `${Math.max(task.progress, 2)}%` }} />
        </div>
      )}
      {task.error && <p className="text-sm text-danger">{task.error}</p>}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </div>
  )
}
