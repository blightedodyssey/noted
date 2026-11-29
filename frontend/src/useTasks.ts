import { useCallback, useEffect, useState } from 'react'
import { api, isActive, type Task } from './api'

const SELECTED = 'noted.selectedTask'
const POLL_MS = 1000

/** Task list + selected task, polled while anything is active. Selection survives reloads. */
export function useTasks() {
  const [tasks, setTasks] = useState<Task[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(() => localStorage.getItem(SELECTED))
  const [loaded, setLoaded] = useState<Task | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  const select = useCallback((id: string | null) => {
    setSelectedId(id)
    if (id) localStorage.setItem(SELECTED, id)
    else localStorage.removeItem(SELECTED)
  }, [])

  /** Force an immediate re-fetch of the list and selected task. */
  const refresh = useCallback(() => setTick((n) => n + 1), [])

  useEffect(() => {
    let live = true
    api.list()
      .then((list) => { if (live) { setTasks(list); setError(null) } })
      .catch((e: Error) => { if (live) setError(e.message) })
    if (selectedId) {
      api.get(selectedId)
        .then((t) => { if (live) setLoaded(t) })
        .catch(() => { if (live) select(null) })
    }
    return () => { live = false }
  }, [selectedId, select, tick])

  const selected = loaded && loaded.task_id === selectedId ? loaded : null
  const anyActive = tasks.some(isActive) || (selected !== null && isActive(selected))
  useEffect(() => {
    if (!anyActive) return
    const timer = setInterval(refresh, POLL_MS)
    return () => clearInterval(timer)
  }, [anyActive, refresh])

  const upsert = useCallback((task: Task) => {
    setTasks((prev) => prev.some((t) => t.task_id === task.task_id)
      ? prev.map((t) => (t.task_id === task.task_id ? task : t))
      : [task, ...prev])
    setLoaded((cur) => (cur === null || cur.task_id === task.task_id ? task : cur))
  }, [])

  return { tasks, selected, selectedId, select, refresh, upsert, error, setSelected: setLoaded }
}
