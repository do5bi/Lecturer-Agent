import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUpRight, ChevronRight, Plus, Search } from 'lucide-react'
import { ConfirmCourseAction, coursePath, Field } from './CourseForms'
import { useResource, type Course } from './courseApi'
import type { MissionCourseProps } from './MissionEditor'
import { changeMission, missionCreatePath, missionLabels, missionPath, missionStatuses, missionsFor, missionsPath,
  studentMissionLabels, type MissionAction, type MissionDetail, type MissionProgress, type MissionStatus,
  type MissionSummary } from './missionApi'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Pill } from './ui'
import { policiesFor } from './policyApi'
import { Sheet } from '../../app/shell/Sheet'
import './missions.css'

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const lifecycle = {
  publish: { label: 'Publish mission', description: 'Publish the saved instructions and deadline for this course?', message: 'Mission published.' },
  archive: { label: 'Archive mission', description: 'Archive this mission and keep its content for future reference?', message: 'Mission archived.' },
  restore: { label: 'Restore to draft', description: 'Restore this mission as a draft so you can review it before publishing?', message: 'Mission restored as a draft.' },
} as const

export function MissionTime({ value }: { value: string }) {
  return <time dateTime={value}>{dateFormat.format(new Date(value))}</time>
}

// Status per enrolled student for the current publication. The lecturer sees the status, never the submission text.
function StudentProgress({ id, revision }: { id: string; revision: string }) {
  const [retry, setRetry] = useState(0)
  const resource = useResource<MissionProgress>(`/missions/${id}/progress?r=${encodeURIComponent(revision)}`, retry)
  const data = resource.state === 'ready' ? resource.data : null
  return <Sheet className="mission-progress" id="mission-progress-title" title="Student progress" note="The status of each student. Their answers stay private.">
    {resource.state === 'loading' && <p role="status">Loading student progress…</p>}
    {resource.state === 'error' && <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button"
      onClick={() => setRetry(value => value + 1)}>Try again</button></p>}
    {data && !data.students.length && <p>No enrolled students have this mission yet.</p>}
    {data && !!data.students.length && <>
      <p role="status">{data.counts.completed} of {data.students.length} completed · {data.counts.in_progress} in progress · {data.counts.assigned} not started
        {data.counts.cancelled ? ` · ${data.counts.cancelled} cancelled` : ''}</p>
      <table>
        <thead><tr><th scope="col">Student</th><th scope="col">Status</th><th scope="col">Last change</th></tr></thead>
        <tbody>{data.students.map((row, index) => <tr key={row.student + index}>
          <td><bdi>{row.student}</bdi></td><td>{studentMissionLabels[row.status]}</td><td><MissionTime value={row.updated_at} /></td>
        </tr>)}</tbody>
      </table>
    </>}
  </Sheet>
}

export function MissionBadge({ status }: { status: MissionStatus }) {
  return <Pill tone={status === 'published' ? 'good' : status === 'draft' ? 'watch' : 'neutral'}>{missionLabels[status]}</Pill>
}

export function MissionLibrary({ courses, loading, error, retry }: MissionCourseProps) {
  const params = useWorkspaceQuery()
  const courseId = params.get('course_id') ?? ''
  const status = missionStatuses.find(item => item === params.get('status')) ?? ''
  const input = (params.get('q') ?? '').slice(0, 120)
  const [search, setSearch] = useState(input.trim())
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 180)
    return () => window.clearTimeout(timer)
  }, [input])
  const query = new URLSearchParams()
  if (courseId) query.set('course_id', courseId)
  if (status) query.set('status', status)
  if (search) query.set('q', search)
  const filtered = Boolean(courseId || status || input)
  const selected = courses.find(item => item.id === courseId)
  const resource = useResource<MissionSummary[]>('/missions?' + query, revision)

  return <section className="missions-page">
    <header className="missions-head">
      <h1 id="workspace-title" tabIndex={-1}>Learning missions</h1>
      {selected?.status !== 'archived' && <WorkspaceLink className="button primary-button" href={missionCreatePath(selected?.id)}>
        <Plus size={16} aria-hidden="true" /> Create a mission
      </WorkspaceLink>}
    </header>
    <div className="missions-filters" role="group" aria-label="Filter missions">
      <label className="course-field"><span>Search by title</span><span className="course-search-input"><Search size={16} aria-hidden="true" />
        <input type="search" value={input} maxLength={120} onChange={event => updateWorkspaceQuery({ q: event.target.value }, true)} />
      </span></label>
      <Field label="Course"><select disabled={loading || !!error} value={courseId} onChange={event => updateWorkspaceQuery({ course_id: event.target.value })}>
        <option value="">All courses</option>
        {courses.map(item => <option value={item.id} key={item.id}>{item.code} · {item.name}{item.status === 'archived' ? ' (archived)' : ''}</option>)}
      </select></Field>
      <Field label="Mission status"><select value={status} onChange={event => updateWorkspaceQuery({ status: event.target.value })}>
        <option value="">All statuses</option>
        {missionStatuses.map(item => <option value={item} key={item}>{missionLabels[item]}</option>)}
      </select></Field>
    </div>
    {error && <p className="course-error" role="alert">{error} <button className="plain-button" type="button" onClick={retry}>Try again</button></p>}
    <div className="missions-results">
      <div className="missions-results-head">
        <p role="status">{resource.state === 'ready' ? `${resource.data.length} ${resource.data.length === 1 ? 'mission' : 'missions'}` : resource.state === 'loading' ? 'Loading missions…' : 'Missions unavailable'}</p>
        {filtered && <button type="button" className="plain-button" onClick={() => updateWorkspaceQuery({ course_id: '', status: '', q: '' })}>Clear filters</button>}
      </div>
      {resource.state === 'error' && <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>}
      {resource.state === 'ready' && (resource.data.length ? <ul aria-label="Learning missions list">
        {resource.data.map(item => <li key={item.id} className="mission-library-row">
          <div className="mission-library-identity">
            <WorkspaceLink className="mission-title-link" href={missionPath(item.id)}>{item.title}<ChevronRight size={16} aria-hidden="true" /></WorkspaceLink>
            <p>{item.course_code} · {item.course_name}</p>
            {item.topic_title && <p>{item.topic_title}</p>}
          </div>
          <MissionBadge status={item.status} />
          <div className="mission-library-times">
            <span>{item.due_at ? <>Due <MissionTime value={item.due_at} /></> : 'No deadline'}</span>
            <small>Updated <MissionTime value={item.updated_at} /></small>
          </div>
        </li>)}
      </ul> : <p className="mission-empty">{filtered ? 'No missions match these filters.' : 'No learning missions yet. Create a mission to save your first draft.'}</p>)}
    </div>
  </section>
}

export function MissionPage({ id, csrf }: { id: string; csrf: string }) {
  const [retry, setRetry] = useState(0)
  const [updated, setUpdated] = useState<MissionDetail | null>(null)
  const [action, setAction] = useState<MissionAction | null>(null)
  const [message, setMessage] = useState('')
  const messageRef = useRef<HTMLParagraphElement>(null)
  useEffect(() => { if (message) messageRef.current?.focus() }, [message])
  const resource = useResource<MissionDetail>('/missions/' + id, retry)
  const mission = updated ?? (resource.state === 'ready' ? resource.data : null)
  const allowed = mission?.course_status === 'active'
  return <div className="missions-page mission-details"><section className="sheet" data-label="Mission" aria-labelledby="workspace-title">
    <WorkspaceLink className="course-back" href={missionsPath}>
      <ArrowLeft size={16} aria-hidden="true" /> Learning missions
    </WorkspaceLink>
    <header className="missions-head">
      <div><h1 id="workspace-title" tabIndex={-1}>{mission?.title ?? 'Mission details'}</h1>
        {mission && <p><WorkspaceLink className="text-link" href={coursePath(mission.course_id)}>{mission.course_code} · {mission.course_name}</WorkspaceLink></p>}
      </div>
      {mission && allowed && <div className="mission-detail-actions">
        {mission.status === 'draft' && <button type="button" className="button primary-button" onClick={() => setAction('publish')}>Publish mission</button>}
        {mission.status === 'archived' ? <button type="button" className="button primary-button" onClick={() => setAction('restore')}>Restore to draft</button>
          : <><WorkspaceLink className="button secondary-button" href={missionPath(id) + '/edit'}>Edit mission</WorkspaceLink>
            <button type="button" className="button secondary-button" onClick={() => setAction('archive')}>Archive mission</button></>}
      </div>}
    </header>
    {message && <p className="course-notice" role="status" ref={messageRef} tabIndex={-1}>{message}</p>}
    {!mission && resource.state === 'loading' && <p role="status">Loading mission…</p>}
    {!mission && resource.state === 'error' && <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button></p>}
    {mission && <>
      {!allowed && <p className="course-notice">Restore this course to make mission changes.</p>}
      <dl className="mission-meta">
        <div><dt>Status</dt><dd><MissionBadge status={mission.status} /></dd></div>
        <div><dt>Due date and time</dt><dd>{mission.due_at ? <MissionTime value={mission.due_at} /> : 'No deadline'}</dd></div>
        <div><dt>Weekly topic</dt><dd>{mission.topic_title ?? 'No weekly topic'}</dd></div>
        <div><dt>Updated</dt><dd><MissionTime value={mission.updated_at} /></dd></div>
      </dl>
      <p className="mission-policy-link"><WorkspaceLink className="text-link" href={policiesFor(mission.course_id)}>Course academic policies</WorkspaceLink></p>
      <div className="mission-copies">
      {mission.description && <section className="mission-detail-copy"><h2>Description</h2><p>{mission.description}</p></section>}
      <section className="mission-detail-copy on-panel"><h2>Instructions</h2><p>{mission.instructions || 'No instructions yet.'}</p></section>
      <section className="mission-detail-copy"><h2>Learning objectives</h2>
        {mission.objectives.length ? <ul>{mission.objectives.map(item => <li key={item.id}>{item.text}{item.archived_at ? ' (archived)' : ''}</li>)}</ul> : <p>No linked objectives.</p>}
      </section>
      </div>
    </>}
    </section>
    {mission && mission.status !== 'draft' && <StudentProgress id={id} revision={mission.status + ':' + (mission.published_at ?? '')} />}
    {action && <ConfirmCourseAction title={lifecycle[action].label + '?'} label={lifecycle[action].label}
      description={lifecycle[action].description} close={() => setAction(null)} operation={async () => {
        setUpdated(await changeMission(id, action, csrf))
        setMessage(lifecycle[action].message)
        setAction(null)
      }} />}
  </div>
}

export function DashboardMissions({ course }: { course: Course }) {
  const [retry, setRetry] = useState(0)
  const resource = useResource<MissionSummary[]>('/missions?' + new URLSearchParams({ course_id: course.id, status: 'published' }), retry)
  const deadlines = resource.state === 'ready' ? resource.data
    .filter(item => item.due_at && Date.parse(item.due_at) >= Date.now())
    .sort((left, right) => Date.parse(left.due_at!) - Date.parse(right.due_at!)).slice(0, 4) : []
  return <Sheet id="missions-title" title="Upcoming missions" note="Published missions with a deadline ahead." actions={<>
    {course.status === 'active' && <WorkspaceLink className="button primary-button" href={missionCreatePath(course.id)}>
      <Plus size={16} aria-hidden="true" /> Create a mission
    </WorkspaceLink>}
    <WorkspaceLink className="text-link" href={missionsFor(course.id)}>Manage missions <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
  </>}>
    {resource.state === 'loading' ? <p className="overview-resource-note" role="status">Loading missions…</p>
      : resource.state === 'error' ? <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button></p>
      : deadlines.length ? <ul className="overview-deadlines">{deadlines.map(item => <li key={item.id}>
        <WorkspaceLink href={missionPath(item.id)}><bdi>{item.title}</bdi><ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>
        <MissionTime value={item.due_at!} />
      </li>)}</ul> : <p className="overview-resource-note">No upcoming published missions.</p>}
  </Sheet>
}
