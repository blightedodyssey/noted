export type Status = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface Segment { start: number; end: number; text: string }

export interface Task {
  task_id: string
  video_id: string | null
  source: string
  kind: 'url' | 'file'
  title: string | null
  status: Status
  stage: string | null
  progress: number
  tier: string | null
  error: string | null
  transcript: Segment[] | null
  summary: string | null
  created_at: number
  updated_at: number
}

export interface ChatMessage { role: 'user' | 'assistant'; content: string }

const KEY_STORAGE = 'noted.apiKey'
export const getApiKey = () => localStorage.getItem(KEY_STORAGE) ?? ''
export const setApiKey = (key: string) =>
  key ? localStorage.setItem(KEY_STORAGE, key) : localStorage.removeItem(KEY_STORAGE)

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const key = getApiKey()
  if (key) headers.set('X-API-Key', key)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const res = await fetch(`/api${path}`, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail ?? detail } catch { /* non-JSON error body */ }
    throw new ApiError(res.status, typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return res.status === 204 ? (undefined as T) : res.json()
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })

export const api = {
  health: () => request<{ ok: boolean; auth_required: boolean; llm_base_url: string }>('/health'),
  list: () => request<Task[]>('/tasks'),
  get: (id: string) => request<Task>(`/tasks/${id}`),
  ingestUrl: (url: string) => post<Task>('/tasks', { url }),
  ingestFile: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<Task>('/tasks/upload', { method: 'POST', body: form })
  },
  cancel: (id: string) => post<Task>(`/tasks/${id}/cancel`),
  retry: (id: string) => post<Task>(`/tasks/${id}/retry`),
  remove: (id: string) => request<void>(`/tasks/${id}`, { method: 'DELETE' }),
  summarize: (id: string) => post<{ summary: string }>(`/tasks/${id}/summary`),
  chatHistory: (id: string) => request<ChatMessage[]>(`/tasks/${id}/chat`),
  chat: (id: string, question: string) => post<{ answer: string }>(`/tasks/${id}/chat`, { question }),
  exportMd: (id: string) => post<{ path: string; filename: string }>(`/tasks/${id}/export`),
}

export const isActive = (t: Pick<Task, 'status'>) => t.status === 'queued' || t.status === 'running'

export function fmtTs(seconds: number): string {
  const s = Math.floor(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${String(m).padStart(2, '0')}:${sec}`
}
