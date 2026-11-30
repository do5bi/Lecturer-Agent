import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, BookOpen, FileText, Plus, Send } from 'lucide-react'
import { apiJson } from '../../app/api'
import { ConfirmCourseAction, Field, useSubmission } from './CourseForms'
import { useResource } from './courseApi'
import type { MissionCourseProps } from './MissionEditor'
import { agentFor, agentMutation, conversationsEndpoint,
  type AgentAnswer, type AgentDirectory, type AgentThread, type Conversation, type Evidence, type Turn } from './agentApi'
import { selectRoute, useWorkspaceQuery, WorkspaceLink } from './routes'
import './central-agent.css'

const labels: Record<AgentAnswer['mode'], string> = {
  evidence: 'Evidence lookup', demo: 'Demo adapter', model: 'AI-generated response', provider_unavailable: 'Model unavailable',
}
const sourceLabels: Record<Evidence['kind'], string> = {
  course: 'Course record', topic: 'Weekly topic', objective: 'Learning objective', roster: 'Enrollment records',
  student: 'Student record', mission: 'Learning mission', policy: 'Academic policy', document: 'Document text',
}

function Source({ item, cited }: { item: Evidence; cited: boolean }) {
  const page = item.file_type === 'pdf' && item.location?.match(/^Page (\d+)$/)
  return <li>
    <div className="agent-source-label">{sourceLabels[item.kind]}{item.location && ' · ' + item.location}{cited && ' · Cited'}</div>
    <div className="agent-source-title">
      {item.kind === 'document'
        ? <a className="text-link" href={item.href + (page ? '?preview=true#page=' + page[1] : '')}
            target={page ? '_blank' : undefined} rel={page ? 'noopener noreferrer' : undefined}>
            {item.title} <ArrowUpRight size={14} aria-hidden="true" />
          </a>
        : <WorkspaceLink className="text-link" href={item.href}>{item.title} <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>}
    </div>
    {item.excerpt && <p>{item.excerpt}</p>}
  </li>
}

function TurnDisplay({ turn }: { turn: Turn }) {
  return <li className="agent-turn">
    <p className="agent-question">{turn.question}</p>
    <h3>{labels[turn.answer.mode]}</h3>
    <p className="agent-response">{turn.answer.message}</p>
    {!!turn.answer.evidence.length && <details className="agent-sources" open={turn.answer.mode !== 'model'}>
      <summary><FileText size={16} aria-hidden="true" /> {turn.answer.evidence.length} sources</summary>
      <ul>{turn.answer.evidence.map(item => <Source key={item.id} item={item} cited={turn.answer.cited_ids.includes(item.id)} />)}</ul>
    </details>}
    {!!turn.answer.limitations.length && <details className="agent-limitations">
      <summary>What’s unavailable</summary>
      <ul>{turn.answer.limitations.map(item => <li key={item}>{item}</li>)}</ul>
    </details>}
  </li>
}

function ThreadView({ thread, csrf, onChange, onDelete }: {
  thread: AgentThread; csrf: string; onChange: () => void; onDelete: () => void
}) {
  const endpoint = conversationsEndpoint(thread.course_id) + '/' + thread.id
  const [title, setTitle] = useState(thread.title)
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [question, setQuestion] = useState('')
  const [includeMaterials, setIncludeMaterials] = useState(false)
  const [older, setOlder] = useState<Turn[]>([])
  const [before, setBefore] = useState(thread.before)
  const [newTurns, setNewTurns] = useState<Turn[]>([])
  const submission = useSubmission()
  const latest = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (newTurns.length) latest.current?.scrollIntoView({ block: 'nearest' })
  }, [newTurns.length])

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question.trim()) return
    void submission.run(async () => {
      const turn = await agentMutation<Turn>(endpoint + '/messages', csrf, 'POST', { question, include_materials: includeMaterials })
      setNewTurns(items => [...items, turn])
      setQuestion('')
      onChange()
    })
  }

  return <section className="agent-thread" aria-label="Selected conversation">
    <header className="agent-thread-head">
      <h2>{title}</h2>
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
    {before !== null && <button type="button" className="plain-button" disabled={submission.busy} onClick={() => void submission.run(async () => {
      const page = await apiJson<AgentThread>(endpoint + '?before=' + before)
      setOlder(items => [...page.turns, ...items])
      setBefore(page.before)
    })}>Load earlier messages</button>}
    {thread.turns.length || older.length || newTurns.length
      ? <ol className="agent-turns">{[...older, ...thread.turns, ...newTurns].map(turn => <TurnDisplay key={turn.id} turn={turn} />)}</ol>
      : <p className="agent-empty">Ask about course topics, published missions, or academic policies.</p>}
    <div ref={latest} />
    <form className="agent-compose" onSubmit={send} autoComplete="off">
      <Field label="Ask about this course">
        <textarea name="question" rows={3} maxLength={4000} required value={question} disabled={submission.busy}
          onChange={event => setQuestion(event.target.value)} placeholder="Which missions are due next?" />
      </Field>
      <div className="agent-compose-actions">
        <label><input type="checkbox" name="include_materials" checked={includeMaterials} disabled={submission.busy}
          onChange={event => setIncludeMaterials(event.target.checked)} /> Search uploaded materials</label>
        <button className="button primary-button" type="submit" disabled={submission.busy || !question.trim()}>
          <Send size={16} aria-hidden="true" /> {submission.busy ? 'Working…' : 'Send question'}
        </button>
      </div>
      {submission.busy && <p role="status">Looking up course evidence…</p>}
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

function CourseAgent({ courseId, csrf }: { courseId: string; csrf: string }) {
  const params = useWorkspaceQuery()
  const conversation = params.get('conversation')
  const endpoint = conversationsEndpoint(courseId)
  const [revision, setRevision] = useState(0)
  const directory = useResource<AgentDirectory>(endpoint, revision)
  const thread = useResource<AgentThread>(conversation ? endpoint + '/' + encodeURIComponent(conversation) : null)
  const [older, setOlder] = useState<Conversation[]>([])
  const [offset, setOffset] = useState<number | null>()
  const submission = useSubmission()
  const refresh = () => {
    setOlder([])
    setOffset(undefined)
    setRevision(value => value + 1)
  }
  const data = directory.state === 'ready' ? directory.data : null
  const more = offset === undefined ? data?.next_offset : offset

  return <>
    {data && <p className="agent-provider" role="status">
      {data.provider === 'evidence' ? 'Evidence lookup · No model provider connected'
        : data.provider === 'demo' ? 'Demo adapter · Sample response with real course evidence' : 'Model connected · Read-only course evidence'}
    </p>}
    <div className="agent-workspace-grid">
      <section className="agent-history" aria-labelledby="agent-history-title">
        <div className="agent-history-head">
          <h2 id="agent-history-title">Conversations</h2>
          <button type="button" className="button secondary-button" disabled={submission.busy} onClick={() => void submission.run(async () => {
            const item = await agentMutation<Conversation>(endpoint, csrf, 'POST', { title: 'New conversation' })
            refresh()
            selectRoute(agentFor(courseId, item.id))
          })}><Plus size={16} aria-hidden="true" /> New conversation</button>
        </div>
        {directory.state === 'loading' && <p role="status">Loading conversations…</p>}
        {directory.state === 'error' && <p className="course-error" role="alert">{directory.message} <button type="button" className="plain-button" onClick={refresh}>Try again</button></p>}
        {data && <ul>{[...new Map([...data.conversations, ...older].map(item => [item.id, item])).values()].map(item =>
          <li key={item.id}><WorkspaceLink href={agentFor(courseId, item.id)} aria-current={item.id === conversation ? 'page' : undefined}>
            {item.title}
          </WorkspaceLink></li>)}</ul>}
        {more !== undefined && more !== null && <button type="button" className="plain-button" disabled={submission.busy} onClick={() => void submission.run(async () => {
          const result = await apiJson<AgentDirectory>(endpoint + '?offset=' + more)
          setOlder(items => [...items, ...result.conversations])
          setOffset(result.next_offset)
        })}>More conversations</button>}
        {data && !data.conversations.length && <p className="agent-empty">No saved conversations for this course.</p>}
        {submission.error && <p className="course-error" role="alert">{submission.error}</p>}
      </section>
      {conversation ? thread.state === 'ready'
        ? <ThreadView key={conversation} thread={thread.data} csrf={csrf} onChange={refresh} onDelete={() => {
          refresh()
          selectRoute(agentFor(courseId))
        }} />
        : thread.state === 'error' ? <p className="course-error" role="alert">{thread.message}</p> : <p role="status">Loading history…</p>
        : <section className="agent-empty-thread"><BookOpen size={23} aria-hidden="true" />
          <h2>Question a course record</h2><p>Start a conversation or open one from this course.</p>
        </section>}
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
      : courseId ? <CourseAgent key={courseId} courseId={courseId} csrf={csrf} /> : <p className="agent-empty">Create a course to start a conversation.</p>}
  </section>
}

export function AgentDesk({ courseId }: { courseId: string }) {
  const resource = useResource<AgentDirectory>(conversationsEndpoint(courseId))
  const latest = resource.state === 'ready' ? resource.data.conversations[0] : null
  return <section className="section-panel agent-desk" aria-labelledby="desk-agent-heading">
    <div><h2 id="desk-agent-heading">Central Lecturer Agent</h2>
      <p>{resource.state === 'ready' && resource.data.provider === 'model'
        ? 'Ask for suggestions grounded in your course evidence.'
        : 'Search course evidence. AI-generated suggestions need a connected model.'}</p>
      {latest && <WorkspaceLink className="text-link" href={agentFor(courseId, latest.id)}>Continue {latest.title}</WorkspaceLink>}
    </div>
    <WorkspaceLink className="button primary-button" href={agentFor(courseId)}>Open Lecturer Agent <ArrowUpRight size={16} aria-hidden="true" /></WorkspaceLink>
  </section>
}
