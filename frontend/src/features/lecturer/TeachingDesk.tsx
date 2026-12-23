import { lazy, Suspense, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowRight, ArrowUpRight, ChevronDown, RotateCw } from 'lucide-react'
import { apiJson, errorMessage } from '../../app/api'
import { analyticsFor } from '../analytics/analyticsApi'
import { agentFor, type AgentAnswer, type Evidence } from './agentApi'
import { Field, useSubmission } from './CourseForms'
import type { Course } from './courseApi'
import {
  analyzeRecommendation, priorityLabels, recommendationEndpoint, recommendationForAgent, refreshRecommendations, reviewRecommendation,
  type Category, type Recommendation, type RecommendationDirectory, type ReviewAction, type ReviewStatus,
} from './recommendationApi'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Dialog } from './ui'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import './decision-desk.css'

const Markdown = lazy(() => import('./AgentMarkdown'))
const states: Record<ReviewStatus, string> = { pending: 'Needs review', accepted: 'Accepted', dismissed: 'Dismissed', resolved: 'Resolved' }
const categories: Record<Category, string> = {
  planning: 'Course planning', materials: 'Learning materials', missions: 'Learning missions',
  policies: 'Academic policies', enrollments: 'Enrollments', strategy: 'Teaching strategy',
}
const reviewTime = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' })
const statusOrder: Record<ReviewStatus, number> = { pending: 0, accepted: 1, dismissed: 2, resolved: 3 }
const reviewButton: Record<ReviewStatus, string> = { pending: 'Review recommendation', accepted: 'Dismiss recommendation', dismissed: 'Reopen recommendation', resolved: '' }
const reviewOptions: Record<ReviewStatus, { action: ReviewAction; label: string }[]> = {
  pending: [{ action: 'accept', label: 'Accept' }, { action: 'dismiss', label: 'Dismiss' }],
  accepted: [{ action: 'dismiss', label: 'Dismiss' }],
  dismissed: [{ action: 'reopen', label: 'Reopen' }],
  resolved: [],
}

function EvidenceList({ items, summary }: { items: Evidence[]; summary?: string }) {
  return <ul className="recommendation-evidence-list">{items.map(source => <li key={source.id}>
    {source.kind === 'document'
      ? <a className="text-link" href={source.href}><bdi>{source.title}</bdi> <ArrowUpRight size={14} aria-hidden="true" /></a>
      : <WorkspaceLink className="text-link" href={source.href}><bdi>{source.title}</bdi> <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>}
    {source.excerpt && source.excerpt !== summary && <p dir="auto">{source.excerpt}</p>}
  </li>)}</ul>
}

function Analysis({ item, csrf }: { item: Recommendation; csrf: string }) {
  const [result, setResult] = useState<AgentAnswer | null>(item.analysis)
  const [failure, setFailure] = useState('')
  const [busy, setBusy] = useState(false)
  const request = useRef<AbortController>(null)
  useEffect(() => () => request.current?.abort(), [])

  async function explore() {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setFailure('')
    try {
      const answer = await analyzeRecommendation(item, csrf, controller.signal)
      setResult(answer.result)
    } catch (error) {
      if (!controller.signal.aborted) setFailure(errorMessage(error))
    } finally {
      request.current = null
      setBusy(false)
    }
  }

  const unavailable = result?.mode === 'provider_unavailable'
  return <section className="recommendation-analysis" aria-label="Lecturer Agent actions">
    <div className="decision-ai-actions">
      {(!result || unavailable) && <button className="button secondary-button" type="button" disabled={busy} onClick={() => void explore()}>
        {busy ? 'Requesting local analysis…' : unavailable || failure ? 'Retry AI analysis' : 'Explore with AI'}
      </button>}
      <WorkspaceLink className="text-link" href={recommendationForAgent(item)}>
        Discuss with Lecturer Agent <ArrowUpRight size={14} aria-hidden="true" />
      </WorkspaceLink>
    </div>
    {result && !unavailable ? <>
      <h3>{result.mode === 'demo' ? 'Demo teaching suggestion' : 'AI teaching suggestion'}</h3>
      <div className="agent-response" dir="auto"><Suspense fallback={<p>{result.message}</p>}><Markdown message={result.message} /></Suspense></div>
      <details className="decision-disclosure">
        <summary>Cited evidence <ChevronDown size={16} aria-hidden="true" /></summary>
        <div className="decision-disclosed"><EvidenceList items={result.evidence.filter(source => result.cited_ids.includes(source.id))} /></div>
      </details>
    </> : <>
      {busy && <p className="recommendation-note" role="status">The local model can take a minute. Course recommendations remain available.</p>}
      {(unavailable || failure) && <div className="recommendation-note">
        <p role="status">{failure || result?.message}</p>
        <WorkspaceLink className="text-link" href={agentFor(item.course_id)}>Check the Lecturer Agent connection <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>
      </div>}
    </>}
  </section>
}

export function TeachingDesk({ course, csrf }: { course: Course; csrf: string }) {
  const params = useWorkspaceQuery()
  const requestedFilter = params.get('recommendation_status') ?? ''
  const filter = Object.hasOwn(states, requestedFilter) ? requestedFilter : ''
  const selected = params.get('recommendation')
  const [directory, setDirectory] = useState<RecommendationDirectory | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [failure, setFailure] = useState('')
  const [notice, setNotice] = useState('')
  const [dialog, setDialog] = useState<string | null>(null)
  const [revision, setRevision] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const shouldFocus = useRef(false)
  const submit = useSubmission()
  const evidenceId = useId()
  const selectedId = useId()
  const archived = course.status === 'archived'

  useEffect(() => {
    const controller = new AbortController()
    setRefreshing(true)
    setFailure('')
    const load = archived
      ? apiJson<RecommendationDirectory>(recommendationEndpoint(course.id), { signal: controller.signal })
      : refreshRecommendations(course.id, csrf, controller.signal)
    void load.then(data => {
      if (!controller.signal.aborted) setDirectory(data)
    }).catch(error => {
      if (!controller.signal.aborted) setFailure(errorMessage(error))
    }).finally(() => {
      if (!controller.signal.aborted) setRefreshing(false)
    })
    return () => controller.abort()
  }, [course.id, archived, csrf, revision])

  const items = directory?.recommendations ?? []
  const filtered = (filter ? items.filter(item => item.status === filter) : [...items])
    .sort((left, right) => statusOrder[left.status] - statusOrder[right.status])
  const entry = filtered.find(item => item.id === selected)
    ?? filtered.find(item => item.status === 'pending')
    ?? (filter || archived ? filtered[0] : undefined)
  const other = filtered.filter(item => item.id !== entry?.id)
  const active = items.filter(item => item.current)
  const refresh = () => setRevision(value => value + 1)

  useLayoutEffect(() => {
    if (!shouldFocus.current) return
    shouldFocus.current = false
    heading.current?.focus()
  }, [entry?.id])

  async function review(action: ReviewAction) {
    if (!entry) return
    await submit.run(async () => {
      const updated = await reviewRecommendation(entry, action, csrf)
      setDirectory(current => current && { ...current, recommendations: current.recommendations.map(item => item.id === updated.id ? updated : item) })
      setDialog(null)
      if (!filter && entry.status === 'pending' && updated.status !== 'pending') {
        shouldFocus.current = true
        updateWorkspaceQuery({ recommendation: '' }, true)
      }
      setNotice(updated.status === 'pending' ? 'Recommendation reopened.' : 'Recommendation ' + states[updated.status].toLowerCase() + '.')
    })
  }

  return <Sheet title="Review queue" note="Your decision is recorded here. Course records change only through their own pages." aside={directory && <>
    <dl className="recommendation-summary">
      <div><dt>Needs review</dt><dd>{active.filter(item => item.status === 'pending').length}</dd></div>
      <div><dt>High priority</dt><dd>{active.filter(item => item.priority === 'high' && item.status === 'pending').length}</dd></div>
      <div><dt>Accepted</dt><dd>{items.filter(item => item.status === 'accepted').length}</dd></div>
      <div><dt>Resolved</dt><dd>{items.filter(item => item.status === 'resolved').length}</dd></div>
    </dl>
    <div className="sheet-controls">
      <Field label="Review status"><select name="recommendation_status" value={filter}
        onChange={event => updateWorkspaceQuery({ recommendation_status: event.target.value, recommendation: '' })}>
        <option value="">All recommendations</option>{Object.entries(states).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></Field>
      {!archived && <button className="button secondary-button" type="button" onClick={refresh} disabled={refreshing || submit.busy}>
        <RotateCw size={15} aria-hidden="true" /> {refreshing ? 'Refreshing…' : 'Refresh recommendations'}
      </button>}
    </div>
  </>}><section className="recommendation-workspace" aria-label="Teaching recommendations" aria-busy={refreshing}>
    {archived && <p className="course-notice">This course is archived. Saved reviews are read-only.</p>}
    {failure && <p className="course-error" role="alert">{failure} <button type="button" className="plain-button" onClick={refresh}>Try again</button></p>}
    {!directory && !failure && <p role="status">Checking course records…</p>}
    {directory && <>
      {notice && <p className="course-notice" role="status">{notice}</p>}
      <div className="decision-desk">
        {entry ? <section className="decision-detail" id={selectedId} aria-labelledby={selectedId + '-title'}>
          <div className="decision-priority-line">
            <span className={'decision-priority priority-' + entry.priority}>{priorityLabels[entry.priority]}</span>
            <span className={'decision-status status-' + entry.status}>{states[entry.status]}</span>
            <span>{entry.origin === 'teaching_suggestion' ? 'Optional teaching suggestion' : categories[entry.category]}</span>
          </div>
          <h2 id={selectedId + '-title'} ref={heading} tabIndex={-1} dir="auto">{entry.title}</h2>
          <p className="decision-impact">{entry.description}</p>
          {entry.current ? <div className="decision-intervention">
            <h3>Suggested action</h3><p>{entry.action}</p>
            <div className="decision-record-actions">
              {entry.status === 'pending' && !archived && <button className="button primary-button" type="button"
                onClick={() => setDialog(entry.id)} disabled={refreshing}>{reviewButton[entry.status]} <ArrowRight size={15} aria-hidden="true" /></button>}
              {entry.status !== 'dismissed' && <WorkspaceLink className={entry.status === 'accepted' ? 'button primary-button' : 'text-link'}
                href={entry.href}>Open relevant record <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>}
              {!archived && (entry.status === 'accepted' || entry.status === 'dismissed') && <button
                className={entry.status === 'accepted' ? 'plain-button' : 'button primary-button'} type="button"
                onClick={() => setDialog(entry.id)} disabled={refreshing}>{reviewButton[entry.status]}</button>}
            </div>
          </div> : <WorkspaceLink className="text-link decision-course-link" href={entry.href}>Open course record <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>}
          <details className="decision-disclosure decision-evidence" id={evidenceId} key={entry.id}>
            <summary>Supporting evidence <ChevronDown size={17} aria-hidden="true" /></summary>
            <div className="decision-disclosed"><EvidenceList items={entry.evidence} summary={entry.description} /></div>
          </details>
          {entry.history.length > 1 && <details className="decision-disclosure">
            <summary>Review history <ChevronDown size={16} aria-hidden="true" /></summary>
            <div className="decision-disclosed"><ol>{[...entry.history].reverse().map((event, index) => <li key={event.at + index}>
              {states[event.status]} · <time dateTime={event.at}>{reviewTime.format(new Date(event.at))}</time>
            </li>)}</ol></div>
          </details>}
          {!archived && entry.current && (entry.status === 'pending' || entry.status === 'accepted') &&
            <Analysis key={entry.id + ':' + directory.evaluated_at} item={entry} csrf={csrf} />}
        </section> : <div className="decision-empty" id={selectedId}>
          <h2 ref={heading} tabIndex={-1}>{archived ? 'No saved recommendations'
            : !filter || filter === 'pending' ? 'No recommendations need review' : 'No recommendations match this filter'}</h2>
          <p className="recommendation-note">{archived ? 'Reviews for this archived course will appear here when available.'
            : filter && filter !== 'pending' ? 'Choose a different review status.'
            : other.length ? 'Select a past recommendation to see its recorded status and history.'
            : 'New recommendations will appear as course records change.'}</p>
        </div>}
        {!!other.length && <section className="other-recommendations" aria-label={entry ? 'Other recommendations' : 'Recommendation history'}>
          <h2>{entry ? 'Other recommendations' : 'Recommendation history'}</h2>
          <ul>{other.map(item => <li key={item.id}>
            <button type="button" className="decision-option" aria-controls={selectedId}
              onClick={() => { shouldFocus.current = true; updateWorkspaceQuery({ recommendation: item.id }) }}>
              <span><bdi>{item.title}</bdi><small>{priorityLabels[item.priority]} <span aria-hidden="true">·</span> {states[item.status]}</small></span>
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </li>)}</ul>
        </section>}
      </div>
      <p className="recommendation-note">These recommendations come from course records only. They do not use student performance data.
        Estimated mastery and common errors, from students who chose to share, are in{' '}
        <WorkspaceLink className="text-link" href={analyticsFor(course.id)}>Learning Analytics</WorkspaceLink>.</p>
      {entry && dialog === entry.id && <Dialog title="Review recommendation" onClose={() => setDialog(null)}>
        <p className="dialog-description">This decision records your review. Course records are changed through their own pages.</p>
        {submit.error && <p className="course-error" role="alert">{submit.error} <button className="plain-button" type="button"
          onClick={() => { setDialog(null); refresh() }}>Refresh recommendations</button></p>}
        <div className="decision-dialog-actions">{reviewOptions[entry.status].map(option => <button type="button" key={option.action}
          className={'button ' + (option.action === 'dismiss' ? 'secondary-button' : 'primary-button')}
          onClick={() => void review(option.action)} disabled={submit.busy}>{option.label}</button>)}</div>
      </Dialog>}
    </>}
  </section></Sheet>
}

export function RecommendationPage({ course, csrf, loading, error, retry, switcher }: {
  course?: Course; csrf: string; loading: boolean; error: string; retry: () => void; switcher: ReactNode
}) {
  return <>
    <PageHead title="Teaching recommendations" detail={<>{switcher}{course?.status === 'archived' && <span>Archived</span>}</>} />
    {!loading && !error && course ? <TeachingDesk key={course.id} course={course} csrf={csrf} /> : <Sheet title="Review queue">
      {loading ? <p role="status">Loading courses…</p> : error
        ? <p className="course-error" role="alert">{error} <button className="plain-button" type="button" onClick={retry}>Try again</button></p>
        : <p>Choose a course above to review its recommendations.</p>}
    </Sheet>}
  </>
}
