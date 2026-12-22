import { useEffect, useMemo, useState } from 'react'
import { errorMessage } from '../../app/api'
import { MemoryControls } from './MemoryControls'
import { studentAgentApi, type Conversation, type Plan, type Status, type Turn } from './agentApi'
import './student-agent.css'

type Props = { courseId: string; csrf: string; contextId?: string | null }
type Pending = { conversation: string; text: string; id: string }

export function StudentAgent(props: Props) {
  return <AgentWorkspace key={JSON.stringify([props.courseId, props.contextId, props.csrf])} {...props} />
}

function AgentWorkspace({ courseId, csrf, contextId = null }: Props) {
  const api = useMemo(() => studentAgentApi(courseId, csrf), [courseId, csrf])
  const [status, setStatus] = useState<Status>()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [more, setMore] = useState<string | null>(null)
  const [selected, setSelected] = useState<Conversation>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [evidence, setEvidence] = useState<{ key: string; excerpt: string }>()
  const [older, setOlder] = useState<number | null>(null)
  const [plan, setPlan] = useState<Plan | null>()
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState<Pending>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    setBusy(true)
    void api.status(controller.signal).then(async value => {
      if (controller.signal.aborted) return
      setStatus(value)
      if (value.state === 'active') {
        const page = await api.conversations(undefined, controller.signal)
        if (!controller.signal.aborted) {
          setConversations(page.items)
          setMore(page.next_after)
        }
      }
    }).catch(failure => {
      if (!controller.signal.aborted) setError(errorMessage(failure))
    }).finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [api])

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setEvidence(undefined)
    try { await action() } catch (failure) { setError(errorMessage(failure)) }
    finally { setBusy(false) }
  }

  return <section className="student-agent" aria-label="Personal Student Agent" aria-busy={busy}>
    <h1>Personal Student Agent</h1>
    {busy && <p role="status">Working…</p>}
    {error && <p role="alert">{error}</p>}
    {status?.state === 'inactive' && <p>This course agent is unavailable while your enrollment or course is inactive.</p>}
    {status?.state === 'unprovisioned' && <button disabled={busy} onClick={() =>
      void run(async () => { setStatus(await api.provision()) })}>Activate agent</button>}
    {status?.state === 'active' && <>
      <div className="student-agent-grid">
        <section className="student-agent-panel" aria-label="Conversations">
          <button disabled={busy} onClick={() => void run(async () => {
            const item = await api.create(`Study session · ${new Date().toLocaleString()}`, contextId)
            setConversations(current => [item, ...current])
            setSelected(item)
            setTurns([])
            setOlder(null)
            setMessage('')
          })}>New conversation</button>
          <ul>{conversations.filter(item => item.context_id === contextId).map(item => <li key={item.id}>
            <button disabled={busy} aria-pressed={selected?.id === item.id} onClick={() => void run(async () => {
              const page = await api.turns(item.id)
              setSelected(item)
              setTurns(page.items)
              setOlder(page.next_before)
              setMessage('')
            })}>{item.title}</button>
          </li>)}</ul>
          {more && <button disabled={busy} onClick={() => void run(async () => {
            const page = await api.conversations(more)
            setConversations(items => [...items, ...page.items.filter(item => !items.some(existing => existing.id === item.id))])
            setMore(page.next_after)
          })}>More conversations</button>}
        </section>
        <section className="student-agent-panel" aria-label="Study conversation">
          {!selected && <p>Choose or create a conversation to study with your course agent.</p>}
          {selected && <>
            <button disabled={busy} onClick={() => {
              if (!window.confirm('Delete this conversation and its messages?')) return
              void run(async () => {
                await api.remove(selected.id)
                setConversations(items => items.filter(item => item.id !== selected.id))
                setSelected(undefined)
                setTurns([])
              })
            }}>Delete conversation</button>
            {older !== null && <button disabled={busy} onClick={() => void run(async () => {
              const page = await api.turns(selected.id, older)
              setTurns(items => [...items, ...page.items])
              setOlder(page.next_before)
            })}>Load older messages</button>}
            {[...turns].reverse().map(turn => <article key={turn.id}>
              <p><strong>You</strong> {turn.question}</p>
              <p><strong>Agent</strong> {turn.reply?.answer ?? 'The previous reply is no longer available.'}</p>
              {turn.reply?.provenance === 'demo' && <p>Demo response</p>}
              {turn.knowledge_basis === 'general_knowledge' && <p>General knowledge</p>}
              {turn.knowledge_basis === 'mixed' && <p>Course sources and general knowledge</p>}
              {turn.knowledge_basis === 'course_sources' && <p>Course sources</p>}
              {turn.citations.length > 0 && <ul aria-label="Course citations">{turn.citations.map(source =>
                <li key={source.id}>
                  <button disabled={busy} aria-expanded={evidence?.key === `${turn.id}:${source.id}`}
                    onClick={() => void run(async () => {
                      const key = `${turn.id}:${source.id}`
                      if (evidence?.key !== key) {
                        const reference = await api.citation(selected.id, turn.id, source.id)
                        setEvidence({ key, excerpt: reference.excerpt })
                      }
                    })}>{source.title}{source.location ? ` · ${source.location}` : ''}</button>
                  {evidence?.key === `${turn.id}:${source.id}` && <blockquote>{evidence.excerpt}</blockquote>}
                </li>)}</ul>}
            </article>)}
            <form onSubmit={event => {
              event.preventDefault()
              const text = message.trim()
              if (!text) return
              const submission = pending?.conversation === selected.id && pending.text === text
                ? pending : { conversation: selected.id, text, id: crypto.randomUUID() }
              setPending(submission)
              void run(async () => {
                const turn = await api.send(selected.id, submission.id, text)
                setTurns(items => [turn, ...items.filter(item => item.id !== turn.id)])
                setMessage('')
                setPending(undefined)
              })
            }}>
              <label>Study question<textarea value={message} maxLength={4000} required disabled={busy}
                onChange={event => setMessage(event.target.value)} /></label>
              <button disabled={busy || !message.trim()}>Send</button>
            </form>
          </>}
        </section>
      </div>
      <section className="student-agent-panel" aria-labelledby="agent-plan">
        <h2 id="agent-plan">Practice plan</h2>
        <button disabled={busy} onClick={() => void run(async () => { setPlan((await api.plans(contextId))[0] ?? null) })}>
          Load saved plan
        </button>{' '}
        <button disabled={busy} onClick={() => void run(async () => { setPlan(await api.plan(contextId)) })}>
          Generate practice plan
        </button>
        {plan === null && <p>No current plan. Generate a plan to get practice activities.</p>}
        {plan && <ol>{plan.items.map(item => <li key={item.objective_id}>
          <strong>{item.objective}</strong> · {item.difficulty}{item.provenance === 'demo' ? ' · Demo evidence' : ''}
          <p>{item.activity}</p>
          <small>{item.activity_basis === 'ai_assisted' ? 'AI-assisted practice' : 'Standard practice'}</small>
          {item.material_titles.length > 0 && <p>Materials: {item.material_titles.join(', ')}</p>}
        </li>)}</ol>}
      </section>
      <MemoryControls api={api} />
    </>}
  </section>
}
