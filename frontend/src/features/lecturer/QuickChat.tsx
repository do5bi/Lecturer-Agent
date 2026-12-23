import { lazy, Suspense, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ArrowUp } from 'lucide-react'
import { apiJson, errorMessage } from '../../app/api'
import { TypingDots } from '../../app/shell/AssistantLauncher'
import { agentFor, agentMutation, conversationsEndpoint, type AgentThread, type Conversation, type Turn } from './agentApi'
import { WorkspaceLink } from './routes'

const AgentMarkdown = lazy(() => import('./AgentMarkdown'))

const suggestions = [
  'Which published learning missions are due next?',
  'What are the learning objectives of this course?',
  'What is the subnet mask for /27?',
]

const storageKey = (courseId: string) => 'cassandra-quick-chat-' + courseId

function readConversation(courseId: string) {
  try { return sessionStorage.getItem(storageKey(courseId)) } catch { return null }
}

function saveConversation(courseId: string, id: string | null) {
  try {
    if (id) sessionStorage.setItem(storageKey(courseId), id)
    else sessionStorage.removeItem(storageKey(courseId))
  } catch { /* The chat still works for this page view. */ }
}

/** A short Lecturer Agent conversation inside the floating chat panel. The full history stays on the Lecturer Agent page. */
export function LecturerQuickChat({ courseId, courseCode, csrf }: { courseId?: string; courseCode?: string; csrf: string }) {
  if (!courseId) return <div className="assistant-body"><p>Choose a course on the Overview page, then ask Cassandra about it.</p></div>
  return <CourseChat key={courseId} courseId={courseId} courseCode={courseCode ?? 'this course'} csrf={csrf} />
}

function CourseChat({ courseId, courseCode, csrf }: { courseId: string; courseCode: string; csrf: string }) {
  const [conversation, setConversation] = useState(() => readConversation(courseId))
  const [turns, setTurns] = useState<Turn[]>([])
  const [pending, setPending] = useState('')
  const [question, setQuestion] = useState('')
  const [error, setError] = useState('')
  const busy = useRef(false)
  const body = useRef<HTMLDivElement>(null)
  const requestId = useRef<string | null>(null)

  useEffect(() => {
    const saved = readConversation(courseId)
    if (!saved) return
    const controller = new AbortController()
    apiJson<AgentThread>(conversationsEndpoint(courseId) + '/' + saved, { signal: controller.signal })
      .then(thread => setTurns(thread.turns))
      .catch(() => { if (!controller.signal.aborted) { saveConversation(courseId, null); setConversation(null) } })
    return () => controller.abort()
  }, [courseId])

  useEffect(() => {
    body.current?.scrollTo({ top: body.current.scrollHeight })
  }, [turns.length, pending])

  async function ask(text: string) {
    const value = text.trim()
    if (!value || busy.current) return
    busy.current = true
    setPending(value)
    setQuestion('')
    setError('')
    requestId.current ??= crypto.randomUUID()
    try {
      let id = conversation
      if (!id) {
        const created = await agentMutation<Conversation>(conversationsEndpoint(courseId), csrf, 'POST', { title: 'Quick chat' })
        id = created.id
        saveConversation(courseId, id)
        setConversation(id)
      }
      const turn = await agentMutation<Turn>(conversationsEndpoint(courseId) + '/' + id + '/messages', csrf, 'POST',
        { question: value, include_materials: true, request_id: requestId.current })
      requestId.current = null
      setTurns(items => items.some(item => item.id === turn.id) ? items : [...items, turn])
    } catch (failure) {
      setQuestion(value)
      setError(errorMessage(failure))
    } finally {
      busy.current = false
      setPending('')
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void ask(question)
  }

  function enter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void ask(question)
    }
  }

  return <>
    <div className="assistant-body" ref={body} aria-live="polite">
      {!turns.length && !pending && <>
        <div className="assistant-bubble from-agent">Hello! I answer from the course records of {courseCode}, and I show the sources I used. Pick a question or write your own.</div>
        <div className="assistant-chips">{suggestions.map(item => <button key={item} type="button" className="assistant-chip" onClick={() => void ask(item)}>{item}</button>)}</div>
      </>}
      {turns.map(turn => <TurnView key={turn.id} turn={turn} courseId={courseId} conversation={conversation} />)}
      {pending && <><div className="assistant-bubble from-user" dir="auto">{pending}</div><TypingDots /></>}
      {error && <p className="assistant-error" role="alert">{error}</p>}
    </div>
    <form className="assistant-form" onSubmit={submit}>
      <textarea aria-label={'Ask about ' + courseCode} placeholder={'Ask about ' + courseCode + '…'} rows={1} maxLength={2000}
        value={question} disabled={!!pending} onChange={event => setQuestion(event.target.value)} onKeyDown={enter} />
      <button type="submit" className="assistant-send" aria-label="Send question" disabled={!!pending || !question.trim()}><ArrowUp size={19} aria-hidden="true" /></button>
    </form>
    <p className="assistant-foot">Full history and sources: <WorkspaceLink href={agentFor(courseId, conversation ?? undefined)}>open the Lecturer Agent</WorkspaceLink></p>
  </>
}

function TurnView({ turn, courseId, conversation }: { turn: Turn; courseId: string; conversation: string | null }) {
  const { answer } = turn
  const sources = answer.evidence.filter(item => answer.cited_ids.includes(item.id))
  return <>
    <div className="assistant-bubble from-user" dir="auto">{turn.question}</div>
    <div className="assistant-bubble from-agent">
      <div className="agent-response" dir="auto"><Suspense fallback={<p>{answer.message}</p>}><AgentMarkdown message={answer.message} /></Suspense></div>
      <div className="assistant-meta">
        {answer.mode === 'demo' && <span className="pill tone-watch">Demo response</span>}
        {answer.mode === 'provider_unavailable' && <span className="pill tone-urgent">Model unavailable</span>}
        {!!sources.length && <WorkspaceLink href={agentFor(courseId, conversation ?? undefined)}>{sources.length === 1 ? '1 source' : sources.length + ' sources'}</WorkspaceLink>}
      </div>
    </div>
  </>
}
