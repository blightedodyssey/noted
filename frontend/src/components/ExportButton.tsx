import { useState } from 'react'
import { api } from '../api'

export function ExportButton({ taskId }: { taskId: string }) {
  const [state, setState] = useState<{ busy: boolean; msg: string | null; ok: boolean }>({
    busy: false, msg: null, ok: true,
  })

  async function exportMd() {
    setState({ busy: true, msg: null, ok: true })
    try {
      const { filename } = await api.exportMd(taskId)
      setState({ busy: false, msg: `Saved ✓ ${filename}`, ok: true })
    } catch (e) {
      setState({ busy: false, msg: (e as Error).message, ok: false })
    }
  }

  return (
    <div className="flex items-center gap-3">
      {state.msg && (
        <span role="status" title={state.msg}
          className={`max-w-40 truncate text-xs ${state.ok ? 'text-success' : 'text-danger'}`}>{state.msg}</span>
      )}
      <button className="btn-primary py-1.5" disabled={state.busy} onClick={() => void exportMd()}>
        {state.busy ? 'Exporting…' : 'Export Markdown'}
      </button>
    </div>
  )
}
