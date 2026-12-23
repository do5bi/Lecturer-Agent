import { lazy, Suspense, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { errorMessage } from '../../app/api'
import { WorkspaceLink } from '../lecturer/routes'
import { coursePath, formatDate, writeStudent, type CourseDetail } from './api'
import { studentAgentApi, type CheckQuestion, type Conversation, type Memory, type Plan, type Preferences, type AgentApi, type Status, type Turn } from '../ai-agent/agentApi'
import { Plus, Send, Sparkles } from 'lucide-react'
import { Sheet } from '../../app/shell/Sheet'
import '../lecturer/central-agent.css'

const suggestions = ['Explain the main idea using an example.', 'Ask me a question to check my understanding.',
  'Give me a hint for getting started.']
const AgentMarkdown = lazy(() => import('../lecturer/AgentMarkdown'))

function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const running = useRef(false)
  async function run(action: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError('')
    try { await action() }
    catch (failure) { setError(errorMessage(failure)) }
    finally { running.current = false; setBusy(false) }
  }
  return { busy, error, run }
}

function ActionState({ busy, error }: { busy: boolean; error: string }) {
  return <>{busy && <p role="status">Working…</p>}{error && <p role="alert" className="course-error">{error}</p>}</>
}

export type CheckResult = { question_id: string; selected: number; correct: number; is_correct: boolean; explanation: string; recorded: boolean }
export type AnswerCheck = (questionId: string, selected: number) => Promise<CheckResult>

// One practice question offered after a chat message. Only the graded answer is saved, never the chat text.
export function CheckCard({ check, answerCheck }: { check: CheckQuestion; answerCheck: AnswerCheck }) {
  const [choice, setChoice] = useState<number>()
  const [result, setResult] = useState<CheckResult>()
  const action = useAction()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (choice === undefined || result) return
    void action.run(async () => setResult(await answerCheck(check.question_id, choice)))
  }
  return <section className="student-check" aria-label="Check question">
    <strong>Let’s check this with a quick question</strong> <span className="pill tone-watch">Demo practice</span>
    <form onSubmit={submit}>
      <fieldset className="student-question" disabled={action.busy || !!result}>
        <legend>{check.prompt}</legend>
        {check.options.map((option, index) => <label key={option}>
          <input type="radio" name={'check-' + check.question_id} value={index} checked={choice === index}
            onChange={() => setChoice(index)} /> {option}
        </label>)}
      </fieldset>
      {!result && <button className="button secondary-button" disabled={action.busy || choice === undefined}>Check my answer</button>}
    </form>
    <ActionState {...action} />
    {result && <div role="status">
      <p><strong>{result.is_correct ? 'Correct.' : `Not quite. The answer is ${check.options[result.correct]}.`}</strong> {result.explanation}</p>
      <p>{result.recorded ? 'Your answer was saved to your learning record.' : 'Your answer was not saved, because learning memory is off.'}</p>
    </div>}
  </section>
}

function Chat({ api, contextId, title, answerCheck, picker }: { api: AgentApi; contextId: string; title: string; answerCheck: AnswerCheck; picker: ReactNode }) {
  const [history, setHistory] = useState<Conversation[]>([])
  const [more, setMore] = useState<string | null>(null)
  const [selected, setSelected] = useState<Conversation>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [older, setOlder] = useState<number | null>(null)
  const [excerpt, setExcerpt] = useState<{ key: string; text: string }>()
  const [message, setMessage] = useState('')
  const [loadError, setLoadError] = useState('')
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const retry = useRef<{ conversation: string; message: string; id: string }>(null)
  const action = useAction()

  useEffect(() => {
    const controller = new AbortController()
    void api.conversations(undefined, controller.signal).then(result => {
      if (!controller.signal.aborted) { setHistory(result.items); setMore(result.next_after) }
    }).catch(failure => {
      if (!controller.signal.aborted) setLoadError(errorMessage(failure))
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [api, revision])

  async function open(item: Conversation) {
    const page = await api.turns(item.id)
    setSelected(item)
    setTurns(page.items)
    setOlder(page.next_before)
    setExcerpt(undefined)
    setMessage('')
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = message.trim()
    if (!selected || !text) return
    const conversation = selected.id
    void action.run(async () => {
      if (retry.current?.conversation !== conversation || retry.current.message !== text) {
        retry.current = { conversation, message: text, id: crypto.randomUUID() }
      }
      const turn = await api.send(conversation, retry.current.id, text)
      retry.current = null
      setTurns(items => [turn, ...items.filter(item => item.id !== turn.id)])
      setMessage('')
    })
  }

  // The newest message stays in view, as in any chat. Loading earlier messages does not move the page.
  const transcript = useRef<HTMLDivElement>(null)
  const newest = turns[0]?.id
  useEffect(() => { transcript.current?.scrollTo({ top: transcript.current.scrollHeight }) }, [selected?.id, newest])

  const conversations = history.filter(item => item.context_id === contextId)
  return <Sheet className="sheet-chat" id="student-conversations" title="Conversations"
    actions={<button type="button" className="button secondary-button" disabled={action.busy || loading} onClick={() => void action.run(async () => {
      const shortTitle = Array.from(title).slice(0, 80).join('')
      const item = await api.create(shortTitle + ' · ' + new Date().toLocaleDateString(), contextId)
      setHistory(items => [item, ...items])
      setSelected(item); setTurns([]); setOlder(null); setMessage(''); setExcerpt(undefined)
    })}><Plus size={16} aria-hidden="true" /> New conversation</button>}
    aside={<section className="chat-list" aria-labelledby="student-conversations">
      {picker}
      {loading && <p role="status">Loading conversations…</p>}
      {loadError && <p role="alert">{loadError} <button className="plain-button" onClick={() => {
        setLoadError(''); setLoading(true); setRevision(value => value + 1)
      }}>Try again</button></p>}
      {!conversations.length && !loading && <p className="agent-empty">No conversations for this study activity yet.</p>}
      <ul>{conversations.map(item => <li key={item.id}>
        <button type="button" aria-pressed={item.id === selected?.id} disabled={action.busy}
          onClick={() => void action.run(() => open(item))}>{item.title}</button>
      </li>)}</ul>
      {more && <button className="plain-button" disabled={action.busy} onClick={() => void action.run(async () => {
        const page = await api.conversations(more)
        setHistory(items => [...items, ...page.items.filter(item => !items.some(old => old.id === item.id))])
        setMore(page.next_after)
      })}>Load more conversations</button>}
    </section>}>
    {!selected ? <div className="agent-context"><ActionState {...action} /><div className="agent-welcome">
      <Sparkles size={30} strokeWidth={1.5} aria-hidden="true" />
      <h3>Study {title}</h3>
      <p>Choose a conversation or start a new one. Your Personal Agent explains, gives hints, and asks you questions.</p>
    </div></div> : <section className="agent-thread" aria-label="Selected conversation">
      <header className="agent-thread-head">
        <h3 dir="auto">{selected.title}</h3>
        <div className="agent-thread-actions"><button type="button" className="plain-button" disabled={action.busy} onClick={() => {
          if (!window.confirm('Delete this conversation and its messages?')) return
          void action.run(async () => {
            await api.remove(selected.id)
            setHistory(items => items.filter(item => item.id !== selected.id))
            setSelected(undefined); setTurns([]); setExcerpt(undefined); setMessage('')
          })
        }}>Delete conversation</button></div>
      </header>
      <div className="agent-transcript" ref={transcript} tabIndex={0} aria-label="Conversation messages">
        {older !== null && <button className="plain-button" disabled={action.busy} onClick={() => void action.run(async () => {
          const page = await api.turns(selected.id, older)
          setTurns(items => [...items, ...page.items]); setOlder(page.next_before)
        })}>Load earlier messages</button>}
        <ol className="agent-turns">{[...turns].reverse().map(turn => <li className="agent-turn" key={turn.id}>
          <div className="agent-question-wrap"><div className="agent-message-meta"><span>You</span></div><p className="agent-question" dir="auto">{turn.question}</p></div>
          <div className="agent-reply student-agent-reply">
          <div className="agent-reply-head"><h4>Agent</h4></div>
          <div className="agent-response">{turn.reply
            ? <Suspense fallback={<p>{turn.reply.answer}</p>}><AgentMarkdown message={turn.reply.answer} /></Suspense>
            : <p>This previous reply is unavailable.</p>}</div>
          {turn.reply?.provenance === 'demo' && <span className="pill tone-watch">Demo response</span>}
          {turn.knowledge_basis === 'general_knowledge' && <span className="pill">General knowledge</span>}
          {turn.knowledge_basis === 'mixed' && <span className="pill">Course sources and general knowledge</span>}
          {turn.reply?.insufficient_evidence && <p>Course evidence is insufficient.</p>}
          {turn.citations.map(source => {
            const key = turn.id + ':' + source.id
            return <div key={key}>
              <button className="plain-button" disabled={action.busy} aria-expanded={excerpt?.key === key}
                onClick={() => void action.run(async () => {
                  if (excerpt?.key === key) { setExcerpt(undefined); return }
                  const result = await api.citation(selected.id, turn.id, source.id)
                  setExcerpt({ key, text: result.excerpt })
                })}>{source.title}{source.location ? ' · ' + source.location : ''}</button>
              {excerpt?.key === key && <p className="student-copy">{excerpt.text}</p>}
            </div>
          })}
          {turn.check && <CheckCard key={turn.check.question_id} check={turn.check} answerCheck={answerCheck} />}
          </div>
        </li>)}</ol>
        {!turns.length && <div className="agent-welcome"><h3>Start with a question</h3>
          <ul>{suggestions.map(item => <li key={item}><button type="button" disabled={action.busy} onClick={() => setMessage(item)}>{item}</button></li>)}</ul></div>}
      </div>
      <form className="agent-compose" onSubmit={send}>
        <label className="course-field"><span>Ask a course question</span><textarea rows={2} value={message}
          required maxLength={4000} disabled={action.busy} onChange={event => setMessage(event.target.value)} /></label>
        <div className="agent-compose-actions"><ActionState {...action} />
          <button className="button primary-button" disabled={action.busy || !message.trim()}><Send size={16} aria-hidden="true" /> Send message</button></div>
      </form>
    </section>}
  </Sheet>
}

function PlanView({ api, contextId, course, picker }: { api: AgentApi; contextId: string; course: CourseDetail; picker: ReactNode }) {
  const [plans, setPlans] = useState<Plan[]>()
  const [loadError, setLoadError] = useState('')
  const action = useAction()
  useEffect(() => {
    const controller = new AbortController()
    void api.plans(contextId, controller.signal).then(items => {
      if (!controller.signal.aborted) setPlans(items)
    }).catch(failure => { if (!controller.signal.aborted) setLoadError(errorMessage(failure)) })
    return () => controller.abort()
  }, [api, contextId])

  return <Sheet title="Learning plan" note="Suggested practice from your learning agent." actions={<>
    <button className="button primary-button" disabled={action.busy} onClick={() => void action.run(async () => {
      setPlans([await api.plan(contextId)]); setLoadError('')
    })}>{plans?.length ? 'Refresh plan' : 'Generate plan'}</button>
    <WorkspaceLink className="button secondary-button" href={coursePath(course.id) + '/practice'}>Open practice</WorkspaceLink>
  </>} aside={<div className="sheet-controls">{picker}</div>}>
    <ActionState {...action} />
    {!plans && !loadError && <p role="status">Loading your plan…</p>}
    {loadError && <p role="alert" className="course-error">{loadError}</p>}
    {plans?.length === 0 && <p>No plan has been generated for this study activity.</p>}
    {plans?.[0] && <ol className="student-feedback">{plans[0].items.map(item => <li key={item.objective_id}>
      <strong>{item.objective}</strong><p>{item.difficulty.replaceAll('_', ' ')} · {item.provenance === 'demo' ? 'Demo recommendation' : 'Suggested'}</p>
      <p>{item.activity}</p>{item.material_titles.length ? <p>Resources: {item.material_titles.join(', ')}</p> : null}
    </li>)}</ol>}
  </Sheet>
}

function PrivacyView({ api }: { api: AgentApi }) {
  const [privacy, setPrivacy] = useState<Preferences>()
  const [memory, setMemory] = useState<Memory>()
  const [loadError, setLoadError] = useState('')
  const [notice, setNotice] = useState('')
  const action = useAction()

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([api.preferences(controller.signal), api.memory(undefined, controller.signal)]).then(([preferences, result]) => {
      if (!controller.signal.aborted) { setPrivacy(preferences); setMemory(result) }
    }).catch(failure => { if (!controller.signal.aborted) setLoadError(errorMessage(failure)) })
    return () => controller.abort()
  }, [api])

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const style = form.get('style') as Preferences['study_style'] | ''
    void action.run(async () => {
      setNotice('')
      setPrivacy(await api.savePreferences({
        study_style: style || null, collect_memory: form.has('memory'), share_lecturer: form.has('lecturer'),
        share_analytics: form.has('analytics'),
      }))
      setNotice('Privacy preferences saved.')
    })
  }

  return <>
    <Sheet title="Learning memory and privacy" note="Your conversations are private. You can allow approved learning summaries to be shared with your lecturer or used for course analytics.">
      <ActionState {...action} />
      {notice && <p role="status">{notice}</p>}
      {loadError && <p role="alert" className="course-error">{loadError}</p>}
      {!privacy && !loadError && <p role="status">Loading privacy preferences…</p>}
      {privacy && <form className="course-form" onSubmit={save} key={JSON.stringify(privacy)}>
        <label className="course-field"><span>Learning preference</span><select name="style" defaultValue={privacy.study_style ?? ''}>
          <option value="">No preference</option><option value="examples">Examples</option>
          <option value="concise">Concise explanations</option><option value="step_by_step">Step-by-step guidance</option>
        </select></label>
        <label><input type="checkbox" name="memory" defaultChecked={privacy.collect_memory} /> Remember verified learning observations</label>
        <label><input type="checkbox" name="lecturer" defaultChecked={privacy.share_lecturer} /> Share approved summaries with my lecturer</label>
        <label><input type="checkbox" name="analytics" defaultChecked={privacy.share_analytics} /> Use approved summaries for course analytics</label>
        <button className="button primary-button" disabled={action.busy}>Save preferences</button>
      </form>}
    </Sheet>
    {memory && <Sheet title="Remembered observations" note="What your agent has noted about your learning. You can remove any of it.">
      {!memory.observations.length && <p>Your agent has no recorded observations.</p>}
      <ul className="student-rows">{memory.observations.map(item => <li key={item.id}>
        <div><strong>{item.outcome.replaceAll('_', ' ')}</strong><p>{formatDate(item.observed_at)}{item.provenance === 'demo' ? ' · Demo observation' : ''}</p></div>
        <button className="button secondary-button" disabled={action.busy} onClick={() => {
          if (!window.confirm('Remove this observation from memory and future sharing?')) return
          void action.run(async () => { await api.erase(item.id); setMemory(await api.memory()); setNotice('Observation removed.') })
        }}>Remove observation</button>
      </li>)}</ul>
      {memory.misconceptions.length > 0 && <ul className="student-bullets">{memory.misconceptions.map(item =>
        <li key={item.objective_id + item.code}>{item.code.replaceAll('_', ' ')} · {item.state.replaceAll('_', ' ')}{item.provenance === 'demo' ? ' · Demo' : ''}</li>)}</ul>}
      {memory.next_before !== null && <button className="plain-button" disabled={action.busy} onClick={() => void action.run(async () => {
        const result = await api.memory(memory.next_before ?? undefined)
        setMemory({ ...result, observations: [...memory.observations, ...result.observations] })
      })}>Load older observations</button>}
    </Sheet>}
  </>
}

export function StudentAgent({ course, csrf, view }: { course: CourseDetail; csrf: string; view: 'agent' | 'plan' | 'privacy' }) {
  const api = useMemo(() => studentAgentApi(course.id, csrf), [course.id, csrf])
  const answerCheck = useMemo<AnswerCheck>(() => (questionId, selected) => writeStudent<CheckResult>(
    coursePath(course.id) + '/practice/checks', csrf, 'POST',
    { attempt_id: crypto.randomUUID(), question_id: questionId, selected }), [course.id, csrf])
  const [state, setState] = useState<Status['state']>()
  const [contextId, setContextId] = useState(course.topics[0]?.id ?? '')
  const [loadError, setLoadError] = useState('')
  const [revision, setRevision] = useState(0)
  const action = useAction()
  useEffect(() => {
    const controller = new AbortController()
    void api.status(controller.signal).then(result => {
      if (!controller.signal.aborted) setState(result.state)
    }).catch(failure => { if (!controller.signal.aborted) setLoadError(errorMessage(failure)) })
    return () => controller.abort()
  }, [api, revision])
  const selected = course.topics.find(topic => topic.id === contextId)

  const heading = view === 'agent' ? 'Conversations' : view === 'plan' ? 'Learning plan' : 'Learning memory and privacy'
  if (!state || state !== 'active') return <Sheet title={heading}>
    <ActionState {...action} />
    {!state && !loadError && <p role="status">Checking agent availability…</p>}
    {loadError && <p role="alert" className="course-error">{loadError} <button className="plain-button" onClick={() => {
      setLoadError(''); setRevision(value => value + 1)
    }}>Try again</button></p>}
    {state === 'inactive' && <p>Agent access for this course is inactive.</p>}
    {state === 'unprovisioned' && <div className="list-empty"><Sparkles size={30} strokeWidth={1.5} aria-hidden="true" />
      <h3>Meet your Personal Agent</h3><p>It explains topics, gives hints, and asks you questions about this course.</p>
      <button className="button primary-button" disabled={action.busy}
        onClick={() => void action.run(async () => setState((await api.provision()).state))}>Activate personal agent</button></div>}
  </Sheet>

  if (view === 'privacy') return <PrivacyView api={api} />
  if (course.revision_assistance === 'disabled' || (view === 'plan' && course.revision_assistance !== 'full_assistance')) {
    return <Sheet title={heading}><p>The course’s lecture-revision policy does not allow this activity.</p></Sheet>
  }
  if (!selected) return <Sheet title={heading}><p>No lecture revision activity is available for AI assistance.</p></Sheet>
  const picker = <label className="course-field student-context"><span>Lecture revision topic</span>
    <select value={contextId} onChange={event => setContextId(event.target.value)}>
      {course.topics.map(topic => <option key={topic.id} value={topic.id}>Week {topic.week} · {topic.title}</option>)}
    </select></label>
  return view === 'plan' ? <PlanView key={contextId} api={api} contextId={contextId} course={course} picker={picker} />
    : <Chat key={contextId} api={api} contextId={contextId} title={selected.title} answerCheck={answerCheck} picker={picker} />
}
