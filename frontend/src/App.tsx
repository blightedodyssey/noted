import { api } from './api'
import { AiPanel } from './components/AiPanel'
import { ExportButton } from './components/ExportButton'
import { Header } from './components/Header'
import { IngestPanel } from './components/IngestPanel'
import { TaskList } from './components/TaskList'
import { TaskProgress } from './components/TaskProgress'
import { TranscriptViewer } from './components/TranscriptViewer'
import { useTasks } from './useTasks'

export default function App() {
  const { tasks, selected, selectedId, select, refresh, upsert, error, setSelected } = useTasks()
  const authError = error?.toLowerCase().includes('api key') ?? false

  async function remove(id: string) {
    if (!confirm('Remove this transcript from the list?')) return
    await api.remove(id).catch(() => undefined)
    if (id === selectedId) select(null)
    refresh()
  }

  const ready = selected?.status === 'completed' && selected.transcript

  return (
    <div className="flex h-full flex-col">
      <Header authError={authError} onKeySaved={refresh} />
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <aside className="max-h-48 shrink-0 overflow-y-auto border-b border-line bg-surface md:max-h-none md:w-72 md:border-b-0 md:border-r">
          <TaskList tasks={tasks} selectedId={selectedId} onSelect={select} onDelete={(id) => void remove(id)} />
        </aside>
        <main className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
          <IngestPanel onCreated={(t) => { upsert(t); select(t.task_id) }} />
          {error && !authError && <p role="alert" className="text-sm text-danger">Backend: {error}</p>}
          {selected ? (
            <>
              <div className="card flex flex-col gap-3 p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <h2 className="truncate text-base font-semibold">{selected.title || selected.video_id || 'Untitled'}</h2>
                    <p className="truncate text-xs text-muted">{selected.kind === 'url' ? selected.source : 'Uploaded file'}</p>
                  </div>
                  {ready && <ExportButton key={selected.task_id} taskId={selected.task_id} />}
                </div>
                <TaskProgress task={selected} onChange={upsert} />
              </div>
              {ready && (
                <div className="grid min-h-[32rem] flex-1 gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
                  <TranscriptViewer segments={selected.transcript!} videoId={selected.video_id} />
                  <AiPanel key={selected.task_id} task={selected}
                    onSummary={(summary) => setSelected({ ...selected, summary })} />
                </div>
              )}
            </>
          ) : (
            <p className="mt-10 text-center text-sm text-muted">Paste a link to get a timestamped transcript.</p>
          )}
        </main>
      </div>
    </div>
  )
}
