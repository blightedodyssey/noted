import { useEffect, useState } from 'react'
import { getApiKey, setApiKey } from '../api'

const THEME = 'noted.theme'

export function Header({ authError, onKeySaved }: { authError: boolean; onKeySaved: () => void }) {
  const [theme, setTheme] = useState(() => localStorage.getItem(THEME) ?? 'dark')
  const [showKey, setShowKey] = useState(false)
  const [key, setKey] = useState(getApiKey)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem(THEME, theme)
  }, [theme])

  const saveKey = () => {
    setApiKey(key.trim())
    setShowKey(false)
    onKeySaved()
  }

  return (
    <header className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-3">
      <h1 className="text-lg font-black tracking-tight">
        noted<span className="text-accent">!</span>
      </h1>
      <span className="hidden text-xs text-muted sm:inline">local-first video notes</span>
      <div className="ml-auto flex items-center gap-2">
        {(showKey || authError) ? (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); saveKey() }}>
            <input type="password" className="field w-48 py-1" placeholder="NOTED_API_KEY" value={key}
              onChange={(e) => setKey(e.target.value)} aria-label="API key" autoComplete="off" />
            <button className="btn-primary py-1">Save</button>
          </form>
        ) : (
          <button className="btn-ghost py-1" onClick={() => setShowKey(true)}>API key</button>
        )}
        <button
          className="btn-ghost py-1"
          onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
        >
          {theme === 'dark' ? '☀' : '☾'}
        </button>
      </div>
    </header>
  )
}
