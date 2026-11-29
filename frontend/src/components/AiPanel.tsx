import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, type ChatMessage, type Task } from '../api'

export function AiPanel({ task, onSummary }: { task: Task; onSummary: (summary: string) => void }) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState<'summary' | 'chat' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let live = true
    api.chatHistory(task.task_id).then((m) => live && setMessages(m)).catch(() => live && setMessages([]))
    return () => { live = false }
  }, [task.task_id])

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'nearest' }) }, [messages])

  async function summarize() {
    setBusy('summary')
    setError(null)
    try { onSummary((await api.summarize(task.task_id)).summary) } catch (e) { setError((e as Error).message) }
    finally { setBusy(null) }
  }

  async function ask(e: FormEvent) {
    e.preventDefault()
    const q = question.trim()
    if (!q) return
    setBusy('chat')
    setError(null)
    setMessages((m) => [...m, { role: 'user', content: q }])
    setQuestion('')
    try {
      const { answer } = await api.chat(task.task_id, q)
      setMessages((m) => [...m, { role: 'assistant', content: answer }])
    } catch (err) {
      setMessages((m) => m.slice(0, -1))
      setQuestion(q)
      setError((err as Error).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="card flex min-h-0 flex-col" aria-label="AI summary and chat">
      <header className="flex items-center gap-2 border-b border-line p-3">
        <h2 className="text-sm font-semibold">AI notes</h2>
        <button className="btn-ghost ml-auto py-1" disabled={busy !== null} onClick={() => void summarize()}>
          {busy === 'summary' ? 'Summarising…' : task.summary ? 'Regenerate summary' : 'Summarise'}
        </button>
      </header>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-sm">
        {task.summary ? (
          <article className="whitespace-pre-wrap rounded-lg border border-line bg-surface-2 p-3 leading-relaxed">
            {task.summary}
          </article>
        ) : (
          <p className="text-muted">Summarise the transcript or ask a question. Runs on your local
            OpenAI-compatible endpoint.</p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`whitespace-pre-wrap rounded-lg px-3 py-2 leading-relaxed ${
            m.role === 'user' ? 'ml-8 bg-accent/15 text-ink' : 'mr-8 border border-line bg-surface-2'}`}>
            {m.content}
          </div>
        ))}
        {busy === 'chat' && <p className="text-muted">Thinking…</p>}
        <div ref={endRef} />
      </div>
      {error && <p role="alert" className="px-3 pb-2 text-sm break-words text-danger [overflow-wrap:anywhere]">{error}</p>}
      <form onSubmit={ask} className="flex gap-2 border-t border-line p-3">
        <input className="field" placeholder="Ask about this video…" value={question}
          onChange={(e) => setQuestion(e.target.value)} disabled={busy !== null} aria-label="Question" />
        <button className="btn-primary" disabled={busy !== null || !question.trim()}>Ask</button>
      </form>
    </section>
  )
}
