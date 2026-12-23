import { useEffect, useState, type FormEvent } from 'react'
import { Loader2, Sparkles } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { ApiError } from '@/lib/api'

interface Template {
  id: string
  title: string
  yaml: string
}

interface Props {
  call: <T>(path: string, payload?: unknown) => Promise<T>
  busy: boolean
  onSave: (yaml: string) => void
}

const FIELD =
  'w-full border border-white/15 bg-[#00171a] px-3 py-2 text-xs text-white focus:border-[#68cad4] focus:outline-none'

/** Write a contract as YAML, starting from a template or an AI suggestion. */
export function ContractYamlEditor({ call, busy, onSave }: Props) {
  const [templates, setTemplates] = useState<Template[]>([])
  const [aiAvailable, setAiAvailable] = useState(false)
  const [yaml, setYaml] = useState('')
  const [task, setTask] = useState('')
  const [notes, setNotes] = useState<string[]>([])
  const [drafting, setDrafting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    Promise.all([
      call<Template[]>('/contracts/templates'),
      call<{ live_model_configured: boolean }>('/triage-runs/config'),
    ])
      .then(([list, config]) => {
        if (!active) return
        setTemplates(list)
        setAiAvailable(config.live_model_configured)
      })
      .catch(() => {
        if (active) setError('Templates could not be loaded. The backend may need an update.')
      })
    return () => {
      active = false
    }
  }, [call])

  const load = (text: string, reviewNotes: string[] = []) => {
    setYaml(text)
    setNotes(reviewNotes)
  }

  const handleDraft = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setDrafting(true)
    try {
      const draft = await call<{ yaml: string; notes: string[] }>('/contracts/draft', {
        task_statement: task.trim(),
      })
      load(draft.yaml, ['AI suggestion. Review every line before you save it.', ...draft.notes])
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'AI drafting failed.')
    } finally {
      setDrafting(false)
    }
  }

  return (
    <div className="space-y-4">
      {error && (
        <div role="alert" className="border border-[#d44c4c]/40 bg-[#b83232]/15 px-4 py-3 text-xs text-[#f3a6a6]">
          {error}
        </div>
      )}

      <div className="space-y-2">
        <div className="text-xs text-white/70">Start from a template</div>
        <div className="flex flex-wrap gap-2">
          {templates.map((t) => (
            <Button key={t.id} type="button" size="sm" variant="secondary" onClick={() => load(t.yaml)}>
              {t.title}
            </Button>
          ))}
        </div>
      </div>

      <form onSubmit={handleDraft} className="space-y-2">
        <label htmlFor="ai-task" className="text-xs text-white/70">
          Or describe the task and let AI suggest a contract
        </label>
        <div className="flex flex-col sm:flex-row gap-3">
          <input
            id="ai-task"
            required
            minLength={5}
            maxLength={4000}
            disabled={!aiAvailable}
            value={task}
            onChange={(e) => setTask(e.target.value)}
            placeholder={
              aiAvailable ? 'Label new issues, nothing else.' : 'Off: no live model is configured on the server'
            }
            className={FIELD}
          />
          <Button type="submit" variant="secondary" disabled={!aiAvailable || drafting}>
            {drafting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            Suggest
          </Button>
        </div>
      </form>

      {notes.length > 0 && (
        <ul role="status" className="border border-white/12 bg-[#00171a] px-4 py-3 text-xs text-white/80 space-y-1">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault()
          onSave(yaml)
        }}
        className="space-y-3"
      >
        <textarea
          required
          rows={16}
          maxLength={20000}
          spellCheck={false}
          aria-label="Contract YAML"
          value={yaml}
          onChange={(e) => setYaml(e.target.value)}
          placeholder="Choose a template or paste contract YAML here."
          className={`${FIELD} font-mono leading-relaxed`}
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-white/60">
            Saves a draft. It protects nothing until someone activates it.
          </p>
          <Button type="submit" disabled={busy}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : 'Save YAML as Draft'}
          </Button>
        </div>
      </form>
    </div>
  )
}
