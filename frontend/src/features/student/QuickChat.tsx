import { lazy, Suspense, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ArrowUp } from 'lucide-react'
import { errorMessage } from '../../app/api'
import { TypingDots } from '../../app/shell/AssistantLauncher'
import { useResource } from '../lecturer/courseApi'
import { WorkspaceLink } from '../lecturer/routes'
import { studentAgentApi, type Status, type Turn } from '../ai-agent/agentApi'
import { coursePath, writeStudent, type Course, type CourseDetail } from './api'
import { CheckCard, type AnswerCheck, type CheckResult } from './StudentAgent'

const AgentMarkdown = lazy(() => import('../lecturer/AgentMarkdown'))

const suggestions = ['Explain the main idea using an example.', 'Ask me a question to check my understanding.', 'Give me a hint for getting started.']

const storageKey = (courseId: string, topicId: string) => `cassandra-student-chat-${courseId}-${topicId}`

function readConversation(courseId: string, topicId: string) {
  try { return sessionStorage.getItem(storageKey(courseId, topicId)) } catch { return null }
}

function saveConversation(courseId: string, topicId: string, id: string) {
  try { sessionStorage.setItem(storageKey(courseId, topicId), id) } catch { /* The chat still works for this page view. */ }
}

/**
 * The Personal Agent inside the floating chat panel. It uses the same rules as the Personal Agent page:
 * the course policy, the agent's activation, and the check question after a reply.
 */
export function StudentQuickChat({ courseId, csrf }: { courseId?: string; csrf: string }) {
  const [chosen, setChosen] = useState<string>()
  const id = courseId ?? chosen
  if (!id) return <CoursePicker onChoose={setChosen} />
  return <CourseChat key={id} courseId={id} csrf={csrf} onBack={courseId ? undefined : () => setChosen(undefined)} />
}

function CoursePicker({ onChoose }: { onChoose: (id: string) => void }) {
  const courses = useResource<Course[]>('/student/courses', 0)
  return <div className="assistant-body">
    <div className="assistant-bubble from-agent">Hello! Which course would you like to study?</div>
    {courses.state === 'loading' && <p role="status">Loading your courses…</p>}
    {courses.state === 'error' && <p className="assistant-error" role="alert">{courses.message}</p>}
    {courses.state === 'ready' && (courses.data.length
      ? <div className="assistant-chips">{courses.data.map(course => <button key={course.id} type="button" className="assistant-chip"
        onClick={() => onChoose(course.id)}>{course.code} · {course.name}</button>)}</div>
      : <p>You are not enrolled in a course yet.</p>)}
  </div>
}

function CourseChat({ courseId, csrf, onBack }: { courseId: string; csrf: string; onBack?: () => void }) {
  const course = useResource<CourseDetail>(coursePath(courseId), 0)
  if (course.state === 'loading') return <div className="assistant-body"><p role="status">Loading the course…</p></div>
  if (course.state === 'error') return <div className="assistant-body"><p className="assistant-error" role="alert">{course.message}</p></div>
  return <AgentChat course={course.data} csrf={csrf} onBack={onBack} />
}

function AgentChat({ course, csrf, onBack }: { course: CourseDetail; csrf: string; onBack?: () => void }) {
  const api = useMemo(() => studentAgentApi(course.id, csrf), [course.id, csrf])
  const answerCheck = useMemo<AnswerCheck>(() => (questionId, selected) => writeStudent<CheckResult>(
    coursePath(course.id) + '/practice/checks', csrf, 'POST',
    { attempt_id: crypto.randomUUID(), question_id: questionId, selected }), [course.id, csrf])
  const [state, setState] = useState<Status['state']>()
  const [topicId, setTopicId] = useState(course.topics[0]?.id ?? '')
  const [turns, setTurns] = useState<Turn[]>([])
  const [pending, setPending] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const busy = useRef(false)
  const requestId = useRef<string | null>(null)
  const body = useRef<HTMLDivElement>(null)
  const topic = course.topics.find(item => item.id === topicId)

  useEffect(() => {
    const controller = new AbortController()
    api.status(controller.signal).then(result => setState(result.state))
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure)) })
    return () => controller.abort()
  }, [api])

  useEffect(() => {
    setTurns([])
    const saved = topicId && readConversation(course.id, topicId)
    if (!saved || state !== 'active') return
    let current = true
    api.turns(saved).then(page => { if (current) setTurns([...page.items].reverse()) }).catch(() => undefined)
    return () => { current = false }
  }, [api, course.id, topicId, state])

  useEffect(() => {
    body.current?.scrollTo({ top: body.current.scrollHeight })
  }, [turns.length, pending])

  async function ask(text: string) {
    const value = text.trim()
    if (!value || !topic || busy.current) return
    busy.current = true
    setPending(value)
    setMessage('')
    setError('')
    requestId.current ??= crypto.randomUUID()
    try {
      let conversation = readConversation(course.id, topic.id)
      if (!conversation) {
        const created = await api.create(Array.from(topic.title).slice(0, 80).join('') + ' · ' + new Date().toLocaleDateString(), topic.id)
        conversation = created.id
        saveConversation(course.id, topic.id, conversation)
      }
      const turn = await api.send(conversation, requestId.current, value)
      requestId.current = null
      setTurns(items => [...items.filter(item => item.id !== turn.id), turn])
    } catch (failure) {
      setMessage(value)
      setError(errorMessage(failure))
    } finally {
      busy.current = false
      setPending('')
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void ask(message)
  }

  function enter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void ask(message)
    }
  }

  const back = onBack && <button type="button" className="plain-button" onClick={onBack}>Choose another course</button>
  if (error && !state) return <div className="assistant-body"><p className="assistant-error" role="alert">{error}</p>{back}</div>
  if (!state) return <div className="assistant-body"><p role="status">Checking your Personal Agent…</p></div>
  if (state !== 'active') return <div className="assistant-body">
    <div className="assistant-bubble from-agent">{state === 'inactive' ? 'Agent access for this course is inactive.'
      : 'Your Personal Agent for ' + course.code + ' is not active yet.'}</div>
    {state === 'unprovisioned' && <div className="assistant-chips"><button type="button" className="assistant-chip" onClick={() => {
      api.provision().then(result => setState(result.state)).catch(failure => setError(errorMessage(failure)))
    }}>Activate my Personal Agent</button></div>}
    {error && <p className="assistant-error" role="alert">{error}</p>}
    {back}
  </div>
  if (course.revision_assistance === 'disabled' || !topic) return <div className="assistant-body">
    <p>{topic ? 'The course’s lecture-revision policy does not allow AI assistance.' : 'No lecture revision activity is available for AI assistance.'}</p>{back}
  </div>

  return <>
    <div className="assistant-body" ref={body} aria-live="polite">
      <label className="assistant-field"><span>Lecture revision topic</span>
        <select value={topicId} disabled={!!pending} onChange={event => setTopicId(event.target.value)}>
          {course.topics.map(item => <option key={item.id} value={item.id}>Week {item.week} · {item.title}</option>)}
        </select>
      </label>
      {!turns.length && !pending && <>
        <div className="assistant-bubble from-agent">Hi! Ask me about {topic.title}. I’ll explain it, and I may give you a quick question to check your understanding.</div>
        <div className="assistant-chips">{suggestions.map(item => <button key={item} type="button" className="assistant-chip" onClick={() => void ask(item)}>{item}</button>)}</div>
      </>}
      {turns.map(turn => <div key={turn.id} className="assistant-turn">
        <div className="assistant-bubble from-user" dir="auto">{turn.question}</div>
        <div className="assistant-bubble from-agent">
          <div className="agent-response" dir="auto">{turn.reply
            ? <Suspense fallback={<p>{turn.reply.answer}</p>}><AgentMarkdown message={turn.reply.answer} /></Suspense>
            : <p>This previous reply is unavailable.</p>}</div>
          {(turn.reply?.provenance === 'demo' || !!turn.citations.length) && <div className="assistant-meta">
            {turn.reply?.provenance === 'demo' && <span className="pill tone-watch">Demo response</span>}
            {!!turn.citations.length && <span>Sources: {turn.citations.map(source => source.title).join(', ')}</span>}
          </div>}
        </div>
        {turn.check && <CheckCard key={turn.check.question_id} check={turn.check} answerCheck={answerCheck} />}
      </div>)}
      {pending && <><div className="assistant-bubble from-user" dir="auto">{pending}</div><TypingDots /></>}
      {error && <p className="assistant-error" role="alert">{error}</p>}
    </div>
    <form className="assistant-form" onSubmit={submit}>
      <textarea aria-label="Ask your Personal Agent" placeholder="Ask about this topic…" rows={1} maxLength={4000}
        value={message} disabled={!!pending} onChange={event => setMessage(event.target.value)} onKeyDown={enter} />
      <button type="submit" className="assistant-send" aria-label="Send message" disabled={!!pending || !message.trim()}><ArrowUp size={19} aria-hidden="true" /></button>
    </form>
    <p className="assistant-foot">Plans, memory and history: <WorkspaceLink href={coursePath(course.id) + '/agent'}>open the Personal Agent</WorkspaceLink>{back && <> · {back}</>}</p>
  </>
}
