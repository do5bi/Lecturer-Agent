import { useState } from 'react'
import { errorMessage } from '../../app/api'
import type { AgentApi, Memory, Preferences } from './agentApi'

export function MemoryControls({ api }: { api: AgentApi }) {
  const [preferences, setPreferences] = useState<Preferences>()
  const [memory, setMemory] = useState<Memory>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setNotice('')
    try { await action() } catch (failure) { setError(errorMessage(failure)) }
    finally { setBusy(false) }
  }

  return <section className="student-agent-panel" aria-labelledby="agent-memory">
    <h2 id="agent-memory">Learning memory and privacy</h2>
    {!preferences && <button disabled={busy} onClick={() => void run(async () => {
      const [settings, observations] = await Promise.all([api.preferences(), api.memory()])
      setPreferences(settings)
      setMemory(observations)
    })}>View memory and privacy settings</button>}
    {preferences && <form onSubmit={event => {
      event.preventDefault()
      void run(async () => { setPreferences(await api.savePreferences(preferences)); setNotice('Settings saved.') })
    }}>
      <label>Study preference
        <select value={preferences.study_style ?? ''} onChange={event => setPreferences({
          ...preferences, study_style: (event.target.value || null) as Preferences['study_style'],
        })}>
          <option value="">No preference</option>
          <option value="examples">Examples</option>
          <option value="concise">Concise explanations</option>
          <option value="step_by_step">Step by step</option>
        </select>
      </label>
      <label><input type="checkbox" checked={preferences.collect_memory} onChange={event =>
        setPreferences({ ...preferences, collect_memory: event.target.checked })} /> Remember new verified practice observations</label>
      <label><input type="checkbox" checked={preferences.share_lecturer} onChange={event =>
        setPreferences({ ...preferences, share_lecturer: event.target.checked })} /> Share misconception summaries with my course lecturer</label>
      <label><input type="checkbox" checked={preferences.share_analytics} onChange={event =>
        setPreferences({ ...preferences, share_analytics: event.target.checked })} /> Share practice observations with course analytics</label>
      <button disabled={busy}>Save settings</button>
    </form>}
    {memory && <div>
      {memory.observations.length === 0 && <p>No verified observations yet.</p>}
      {memory.misconceptions.length > 0 && <ul>{memory.misconceptions.map(item =>
        <li key={`${item.objective_id}-${item.code}-${item.provenance}`}>{item.code.replaceAll('_', ' ')} · {item.state}
          {item.provenance === 'demo' ? ' · Demo' : ''}
          {item.practice_plan_id !== null ? ' · Follow-up linked to a practice plan' : ''}</li>)}</ul>}
      <ul>{memory.observations.map(item => <li key={item.id}>
        {new Date(item.observed_at).toLocaleDateString()} · {item.outcome}{item.provenance === 'demo' ? ' · Demo' : ''}{' '}
        <button disabled={busy} aria-label={`Remove observation ${item.id}`} onClick={() => void run(async () => {
          await api.erase(item.id)
          setMemory(await api.memory())
          setNotice('Observation removed.')
        })}>Remove</button>
      </li>)}</ul>
      {memory.next_before !== null && <button disabled={busy} onClick={() => void run(async () => {
        const next = await api.memory(memory.next_before ?? undefined)
        setMemory({ ...next, observations: [...memory.observations, ...next.observations] })
      })}>Load older observations</button>}
    </div>}
    {busy && <p role="status">Updating…</p>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
  </section>
}
