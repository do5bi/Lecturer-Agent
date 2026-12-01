import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, BookOpen, Copy, FileText, Plus, Send } from 'lucide-react'
import { apiJson } from '../../app/api'
import { ConfirmCourseAction, Field, useSubmission } from './CourseForms'
import { useResource } from './courseApi'
import type { MissionCourseProps } from './MissionEditor'
import { agentFor, agentMutation, conversationsEndpoint, providerEndpoint,
  type AgentAnswer, type AgentDirectory, type AgentThread, type Conversation, type Evidence, type ProviderStatus, type Turn } from './agentApi'
import { recommendationEndpoint, type Recommendation } from './recommendationApi'
import { selectRoute, useWorkspaceQuery, WorkspaceLink } from './routes'
import './central-agent.css'

const labels: Record<AgentAnswer['mode'], string> = {
  evidence: 'Evidence lookup', demo: 'Demo adapter', model: 'AI-generated response', provider_unavailable: 'Model unavailable',
}
const sourceLabels: Record<Evidence['kind'], string> = {
  course: 'Course record', topic: 'Weekly topic', objective: 'Learning objective', roster: 'Enrollment records',
  student: 'Student record', mission: 'Learning mission', policy: 'Academic policy', document: 'Document text',
}

function Source({ item }: { item: Evidence }) {
  const page = item.file_type === 'pdf' && item.location?.match(/^Page (\d+)$/)
  return <li>
    <div className="agent-source-label">{sourceLabels[item.kind]}{item.location && ' · ' + item.location}</div>
    <div className="agent-source-title">
      {item.kind === 'document'
        ? <a className="text-link" href={item.href + (page ? '?preview=true#page=' + page[1] : '')}
            target={page ? '_blank' : undefined} rel={page ? 'noopener noreferrer' : undefined}>
            <bdi>{item.title}</bdi> <ArrowUpRight size={14} aria-hidden="true" />
          </a>
        : <WorkspaceLink className="text-link" href={item.href}>{item.title} <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>}
    </div>
    {item.excerpt && <p dir="auto">{item.excerpt}</p>}
  </li>
}

const timeFormat = new Intl.DateTimeFormat('en', { hour: 'numeric', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' })
const AgentMarkdown = lazy(() => import('./AgentMarkdown'))

function SourceList({ title, items, initiallyOpen = false }: { title: string; items: Evidence[]; initiallyOpen?: boolean }) {
  if (!items.length) return null
  return <details className="agent-sources" open={initiallyOpen}>
    <summary><FileText size={15} aria-hidden="true" /> {title} ({items.length})</summary>
    <ul>{items.map(item => <Source key={item.id} item={item} />)}</ul>
  </details>
}

function TurnDisplay({ turn, onRetry, busy }: { turn: Turn; onRetry?: () => void; busy: boolean }) {
  const [copyStatus, setCopyStatus] = useState('')
  const response = useRef<HTMLDivElement>(null)
  const { answer } = turn
  const date = new Date(turn.created_at)
  const cited = new Set(answer.cited_ids)
  return <li className="agent-turn">
    <div className="agent-question-wrap">
      <div className="agent-message-meta"><span>You</span>
        <time dateTime={turn.created_at} title={dateFormat.format(date)}>{timeFormat.format(date)}</time>
      </div>
      <p className="agent-question" dir="auto">{turn.question}</p>
    </div>
    <div className="agent-reply">
      <div className="agent-reply-head">
        <h3>{labels[answer.mode]}</h3>
        {(answer.mode === 'model' || answer.mode === 'demo') && <button type="button" className="plain-button agent-copy" onClick={async () => {
          try {
            await navigator.clipboard.writeText(response.current?.innerText ?? answer.message)
            setCopyStatus('Answer copied.')
          } catch {
            setCopyStatus('Could not copy the answer.')
          }
        }}><Copy size={14} aria-hidden="true" /> {copyStatus === 'Answer copied.' ? 'Copied' : 'Copy answer'}</button>}
      </div>
      <span className="sr-only" role="status">{copyStatus}</span>
      <div className="agent-response" dir="auto" ref={response}>
        {answer.mode === 'model' || answer.mode === 'demo'
          ? <Suspense fallback={<p>{answer.message}</p>}><AgentMarkdown message={answer.message} /></Suspense>
          : <p>{answer.message}</p>}
      </div>
      {answer.insufficient_evidence && <p className="agent-response-note">The available course evidence is insufficient for a fully grounded answer.</p>}
      {onRetry && <button type="button" className="plain-button" disabled={busy} onClick={onRetry}>Retry question</button>}
      <SourceList key={'cited-' + answer.mode} title="Cited sources" items={answer.evidence.filter(item => cited.has(item.id))} />
      <SourceList key={'other-' + answer.mode} title={cited.size ? 'Additional evidence' : 'Retrieved evidence'}
        items={answer.evidence.filter(item => !cited.has(item.id))} initiallyOpen={answer.mode !== 'model'} />
      {!!answer.limitations.length && <details className="agent-limitations">
        <summary>What’s unavailable</summary>
        <ul>{answer.limitations.map(item => <li key={item}>{item}</li>)}</ul>
      </details>}
    </div>
  </li>
}

const suggestedQuestions = [
  'What are the learning objectives of this course?',
  'Which published learning missions are due next?',
  'Suggest teaching activities for the current topic, if one is recorded.',
  'Summarize the academic policies for this course.',
]

function AgentWelcome({ courseCode, onQuestion }: { courseCode: string; onQuestion: (question: string) => void }) {
  return <div className="agent-welcome">
    <BookOpen size={23} aria-hidden="true" />
    <h2>Ask about {courseCode}</h2>
    <p>Explore your course records and follow the sources behind an answer.</p>
    <ul>{suggestedQuestions.map(question => <li key={question}>
      <button type="button" onClick={() => onQuestion(question)}>{question}<ArrowUpRight size={14} aria-hidden="true" /></button>
    </li>)}</ul>
  </div>
}

type Draft = { question: string; includeMaterials: boolean; requestId?: string }
type ActiveRequest = { controller: AbortController; id: string; cancellation?: Promise<unknown> }
const emptyDraft: Draft = { question: '', includeMaterials: false }

function ThreadView({ thread, csrf, onChange, onDelete, onStatusCheck, modelMode, courseCode, draft, onDraft }: {
  thread: AgentThread; csrf: string; onChange: () => void; onDelete: () => void; onStatusCheck: () => void; modelMode: boolean
  courseCode: string; draft: Draft; onDraft: (draft: Draft) => void
}) {
  const endpoint = conversationsEndpoint(thread.course_id) + '/' + thread.id
  const [title, setTitle] = useState(thread.title)
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const { question, includeMaterials } = draft
  const [notice, setNotice] = useState('')
  const [replies, setReplies] = useState<Record<string, Turn>>({})
  const [older, setOlder] = useState<Turn[]>([])
  const [before, setBefore] = useState(thread.before)
  const [newTurns, setNewTurns] = useState<Turn[]>([])
  const submission = useSubmission()
  const transcript = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const retryRequest = useRef<{ turnId: string; requestId: string }>(null)
  const turns = [...older, ...thread.turns, ...newTurns].map(turn => replies[turn.id] ?? turn)
  const last = turns.at(-1)
  const inFlight = useRef<ActiveRequest>(null)
  const [generating, setGenerating] = useState(false)
  const [stopping, setStopping] = useState(false)
  useEffect(() => () => inFlight.current?.controller.abort(), [])

  useEffect(() => {
    if (transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight
  }, [newTurns.length, replies, generating])

  function choose(question: string) {
    onDraft({ question, includeMaterials })
    composer.current?.focus()
  }

  function sendQuestion(retry?: Turn) {
    if ((!retry && !question.trim()) || inFlight.current || submission.busy) return
    const id = (retry
      ? (retryRequest.current?.turnId === retry.id ? retryRequest.current.requestId : undefined)
      : draft.requestId) ?? crypto.randomUUID()
    const controller = new AbortController()
    const active: ActiveRequest = { controller, id }
    inFlight.current = active
    setGenerating(true)
    setNotice('')
    void submission.run(async () => {
      try {
        let turn: Turn
        if (retry) {
          retryRequest.current = { turnId: retry.id, requestId: id }
          turn = await agentMutation<Turn>(endpoint + '/messages/' + retry.id + '/retry', csrf, 'POST',
            { request_id: id }, controller.signal)
          retryRequest.current = null
          setReplies(items => ({ ...items, [turn.id]: turn }))
        } else {
          onDraft({ ...draft, requestId: id })
          turn = await agentMutation<Turn>(endpoint + '/messages', csrf, 'POST',
            { question, include_materials: includeMaterials, request_id: id }, controller.signal)
          setNewTurns(items => turns.some(item => item.id === turn.id) ? items : [...items, turn])
          onDraft({ question: '', includeMaterials })
        }
        if (turn.conversation_title) setTitle(turn.conversation_title)
        onChange()
        if (turn.answer.failure_code) onStatusCheck()
      } catch (error) {
        if (controller.signal.aborted) {
          await active.cancellation
          setNotice('Request cancelled.')
        } else {
          onStatusCheck()
          throw error
        }
      } finally {
        inFlight.current = null
        setGenerating(false)
        setStopping(false)
      }
    })
  }

  function cancel() {
    const active = inFlight.current
    if (!active || active.cancellation) return
    setStopping(true)
    active.cancellation = agentMutation(endpoint + '/requests/' + active.id + '/cancel', csrf, 'POST',
      undefined, AbortSignal.timeout(3500)).catch(() => undefined)
    active.controller.abort()
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    sendQuestion()
  }

  return <section className="agent-thread" aria-label="Selected conversation">
    <header className="agent-thread-head">
      <h2 dir="auto">{title}</h2>
      <div className="agent-thread-actions">
        <button type="button" className="plain-button" disabled={submission.busy} onClick={() => setRenaming(value => !value)}>Rename</button>
        <button type="button" className="plain-button" disabled={submission.busy} onClick={() => setDeleting(true)}>Delete</button>
      </div>
    </header>
    {renaming && <form className="agent-rename" onSubmit={event => {
      event.preventDefault()
      const value = String(new FormData(event.currentTarget).get('title') ?? '').trim()
      if (value) void submission.run(async () => {
        const saved = await agentMutation<Conversation>(endpoint, csrf, 'PATCH', { title: value })
        setTitle(saved.title)
        setRenaming(false)
        onChange()
      })
    }}>
      <Field label="Conversation title"><input name="title" maxLength={120} required defaultValue={title} /></Field>
      <button type="submit" className="button secondary-button" disabled={submission.busy}>Save title</button>
    </form>}
    <div className="agent-transcript" ref={transcript} tabIndex={0} aria-label="Conversation messages">
    {before !== null && <button type="button" className="plain-button" disabled={submission.busy} onClick={() => void submission.run(async () => {
      const scroll = transcript.current
      const position = scroll?.scrollTop ?? 0
      const height = scroll?.scrollHeight ?? 0
      const page = await apiJson<AgentThread>(endpoint + '?before=' + before)
      setOlder(items => [...page.turns, ...items])
      setBefore(page.before)
      requestAnimationFrame(() => {
        if (scroll) scroll.scrollTop = position + scroll.scrollHeight - height
      })
    })}>Load earlier messages</button>}
    {turns.length
      ? <ol className="agent-turns">{turns.map(turn => <TurnDisplay key={turn.id} turn={turn}
        onRetry={turn.id === last?.id && turn.answer.failure_code ? () => sendQuestion(turn) : undefined}
        busy={submission.busy} />)}</ol>
      : <AgentWelcome courseCode={courseCode} onQuestion={choose} />}
    </div>
    <form className="agent-compose" onSubmit={send} autoComplete="off">
      <Field label="Ask about this course">
        <textarea name="question" dir="auto" rows={2} maxLength={4000} required value={question} readOnly={submission.busy} ref={composer}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault()
              if (!event.repeat) sendQuestion()
            }
          }}
          onChange={event => {
            setNotice('')
            onDraft({ question: event.target.value, includeMaterials })
          }} placeholder="Which missions are due next?" />
      </Field>
      <div className="agent-compose-actions">
        <label><input type="checkbox" name="include_materials" checked={includeMaterials} disabled={submission.busy}
          onChange={event => onDraft({ question, includeMaterials: event.target.checked })} /> Search uploaded materials</label>
        <button className="button primary-button" type="submit" disabled={submission.busy || !question.trim()}>
          <Send size={16} aria-hidden="true" /> {submission.busy ? 'Working…' : 'Send question'}
        </button>
      </div>
      {generating && <div className="agent-generating">
        <p role="status">{modelMode ? 'Preparing course evidence and generating locally…' : 'Looking up course evidence…'}</p>
        <button type="button" className="plain-button" disabled={stopping} onClick={cancel}>
          {stopping ? 'Cancelling…' : 'Cancel request'}
        </button>
      </div>}
      {notice && <p className="agent-response-note" role="status">{notice}</p>}
      {submission.error && <p className="course-error" role="alert">{submission.error}</p>}
    </form>
    {deleting && <ConfirmCourseAction title="Delete this conversation?" label="Delete conversation"
      description="This permanently removes the conversation and its messages."
      close={() => setDeleting(false)} operation={async () => {
        await agentMutation(endpoint, csrf, 'DELETE')
        onDelete()
      }} />}
  </section>
}

function CourseAgent({ courseId, courseCode, csrf }: { courseId: string; courseCode: string; csrf: string }) {
  const params = useWorkspaceQuery()
  const conversation = params.get('conversation')
  const recommendation = params.get('recommendation')
  const context = useResource<Recommendation>(!conversation && recommendation
    ? recommendationEndpoint(courseId) + '/' + encodeURIComponent(recommendation) : null)
  const endpoint = conversationsEndpoint(courseId)
  const [revision, setRevision] = useState(0)
  const directoryVersion = useRef(0)
  const [search, setSearch] = useState('')
  const [historyOpen, setHistoryOpen] = useState(false)
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const creating = useRef(false)
  const directoryPath = endpoint + '?' + new URLSearchParams({ q: search.trim() })
  const directory = useResource<AgentDirectory>(directoryPath, revision)
  const [statusRevision, setStatusRevision] = useState(0)
  const readiness = useResource<ProviderStatus>(providerEndpoint(courseId), statusRevision)
  const checkStatus = () => setStatusRevision(value => value + 1)
  const status = readiness.state === 'ready' ? readiness.data : null
  const thread = useResource<AgentThread>(conversation ? endpoint + '/' + encodeURIComponent(conversation) : null)
  const [older, setOlder] = useState<Conversation[]>([])
  const [offset, setOffset] = useState<number | null>()
  const submission = useSubmission()
  const refresh = () => {
    directoryVersion.current++
    setOlder([])
    setOffset(undefined)
    setRevision(value => value + 1)
  }
  const data = directory.state === 'ready' ? directory.data : null
  const more = offset === undefined ? data?.next_offset : offset

  function createConversation(question = '') {
    if (submission.busy || creating.current) return
    creating.current = true
    void submission.run(async () => {
      try {
        const item = await agentMutation<Conversation>(endpoint, csrf, 'POST', { title: 'New conversation' })
        if (question) setDrafts(items => ({ ...items, [item.id]: { ...emptyDraft, question } }))
        setSearch('')
        setHistoryOpen(false)
        refresh()
        selectRoute(agentFor(courseId, item.id))
      } finally {
        creating.current = false
      }
    })
  }

  return <>
    <div className="agent-provider">
      <p role="status">
        {status?.provider === 'ollama' ? <>
          <strong>Ollama · <bdi>{status.model}</bdi></strong>
          {' · '}{status.state === 'ready' ? 'Ready for local inference' : status.state === 'busy' ? 'Local model busy' : status.detail}
        </> : status?.provider === 'mock' ? 'Demo adapter · Sample response with real course evidence'
          : status?.provider === 'evidence' ? 'Evidence lookup · No model provider connected'
          : readiness.state === 'error' ? 'Unable to check provider availability.'
          : status?.provider === 'model' ? 'Model connected · Read-only course evidence' : 'Checking local provider…'}
      </p>
      {(status?.provider === 'ollama' || readiness.state === 'error') &&
        <button type="button" className="plain-button" onClick={checkStatus}>Check connection</button>}
    </div>
    {conversation && <button type="button" className="agent-history-toggle button secondary-button"
      aria-expanded={historyOpen} aria-controls="agent-history" onClick={() => setHistoryOpen(value => !value)}>Conversations</button>}
    <div className="agent-workspace-grid">
      <section id="agent-history" className="agent-history" data-mobile-hidden={!!conversation && !historyOpen} aria-labelledby="agent-history-title">
        <div className="agent-history-head">
          <h2 id="agent-history-title">Conversations</h2>
          <button type="button" className="button secondary-button" disabled={submission.busy} onClick={() => createConversation()}><Plus size={16} aria-hidden="true" /> New conversation</button>
        </div>
        <Field label="Search conversations"><input type="search" name="conversation_search" value={search} maxLength={120}
          onChange={event => { setSearch(event.target.value); refresh() }} placeholder="Search by title" /></Field>
        {directory.state === 'loading' && <p role="status">Loading conversations…</p>}
        {directory.state === 'error' && <p className="course-error" role="alert">{directory.message} <button type="button" className="plain-button" onClick={refresh}>Try again</button></p>}
        {data && <ul>{[...new Map([...data.conversations, ...older].map(item => [item.id, item])).values()].map(item =>
          <li key={item.id}><WorkspaceLink href={agentFor(courseId, item.id)} aria-label={item.title} aria-current={item.id === conversation ? 'page' : undefined} onClick={() => setHistoryOpen(false)}>
            <bdi>{item.title}</bdi>
            <time dateTime={item.updated_at} title={dateFormat.format(new Date(item.updated_at))}>{dateFormat.format(new Date(item.updated_at))}</time>
          </WorkspaceLink></li>)}</ul>}
        {more !== undefined && more !== null && <button type="button" className="plain-button" disabled={submission.busy} onClick={() => void submission.run(async () => {
          const version = directoryVersion.current
          const result = await apiJson<AgentDirectory>(directoryPath + '&offset=' + more)
          if (version !== directoryVersion.current) return
          setOlder(items => [...items, ...result.conversations])
          setOffset(result.next_offset)
        })}>More conversations</button>}
        {data && !data.conversations.length && <p className="agent-empty">{search.trim() ? "No conversations match your search." : "No saved conversations for this course."}</p>}
        {submission.error && <p className="course-error" role="alert">{submission.error}</p>}
      </section>
      {conversation ? thread.state === 'ready'
        ? <ThreadView key={conversation} thread={thread.data} csrf={csrf} onChange={refresh} onStatusCheck={checkStatus}
          courseCode={courseCode} draft={drafts[conversation] ?? emptyDraft}
          onDraft={draft => setDrafts(items => ({ ...items, [conversation]: draft }))}
          modelMode={data?.provider === 'model' || status?.provider === 'ollama'} onDelete={() => {
          setDrafts(items => {
            const next = { ...items }
            delete next[conversation]
            return next
          })
          refresh()
          selectRoute(agentFor(courseId))
        }} />
        : thread.state === 'error' ? <p className="course-error" role="alert">{thread.message}</p> : <p role="status">Loading history…</p>
        : <div className="agent-context">
          {recommendation && context.state === 'loading' && <p role="status">Loading the recommendation…</p>}
          {context.state === 'ready' && context.data.current && <section className="course-notice">
            <h2>Recommendation context</h2>
            <p dir="auto">{context.data.title}</p>
            <button className="button secondary-button" type="button" disabled={submission.busy} onClick={() => {
              const item = context.data
              createConversation('Suggest a lecturer-led activity for this recommendation: ' + item.title + '. ' + item.description)
            }}>Start with this recommendation</button>
          </section>}
          {recommendation && (context.state === 'error' || context.state === 'ready' && !context.data.current)
            && <p className="agent-empty" role="status">This recommendation is unavailable for the selected course.</p>}
          <AgentWelcome courseCode={courseCode} onQuestion={createConversation} />
        </div>}
    </div>
  </>
}

export function CentralAgent({ courses, loading, error, retry, csrf, selectedCourseId }: MissionCourseProps & { csrf: string; selectedCourseId?: string }) {
  const courseId = useWorkspaceQuery().get('course_id') ?? selectedCourseId ?? courses[0]?.id ?? ''
  return <section className="agent-page">
    <header className="agent-page-heading">
      <div><h1 id="workspace-title" tabIndex={-1}>Central Lecturer Agent</h1>
        <p>Find course evidence and keep a private record of your questions.</p></div>
      {!!courses.length && <Field label="Course"><select name="course" value={courseId} onChange={event => selectRoute(agentFor(event.target.value))}>
        {!courses.some(item => item.id === courseId) && <option value={courseId}>Choose a course</option>}
        {courses.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}{item.status === 'archived' ? ' (archived)' : ''}</option>)}
      </select></Field>}
    </header>
    {loading ? <p role="status">Loading courses…</p> : error
      ? <p role="alert" className="course-error">{error} <button type="button" className="plain-button" onClick={retry}>Try again</button></p>
      : courseId ? <CourseAgent key={courseId} courseId={courseId} courseCode={courses.find(item => item.id === courseId)?.code ?? "this course"} csrf={csrf} /> : <p className="agent-empty">Create a course to start a conversation.</p>}
  </section>
}
