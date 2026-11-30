import { useEffect, useState } from 'react'
import { Archive, ClipboardList, ShieldCheck, ArrowLeft, ArrowUpRight, BookOpen, CalendarDays, ChevronRight, ListChecks, Pencil, Plus, RotateCcw, Search } from 'lucide-react'
import { courseMutation, planCount, semesters, useResource, type Course, type CourseDetail, type CourseStatus } from './courseApi'
import { ConfirmCourseAction, CourseItemEditor, coursePath, coursesPath, type ItemEditor } from './CourseForms'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Pill } from './ui'
import { materialsFor } from './materialApi'
import { missionsFor } from './missionApi'
import { policiesFor } from './policyApi'
import { CourseRoster } from './Students'
import './courses.css'

export function CourseStatusPill({ status }: { status: CourseStatus }) {
  return <Pill tone={status === 'active' ? 'good' : 'neutral'}>{status === 'active' ? 'Active' : 'Archived'}</Pill>
}

export function CourseIndex({ archived, revision }: { archived: boolean, revision: number }) {
  const params = useWorkspaceQuery()
  const input = (params.get('q') ?? '').slice(0, 120)
  const [search, setSearch] = useState(input.trim())
  const semester = semesters.find(option => option === params.get('semester')) ?? ''
  const statusParam = params.get('status')
  const status = !archived && (statusParam === 'active' || statusParam === 'archived') ? statusParam : ''
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 180)
    return () => window.clearTimeout(timer)
  }, [input])

  const query = new URLSearchParams()
  if (search) query.set('q', search)
  if (semester) query.set('semester', semester)
  if (archived || status) query.set('status', archived ? 'archived' : status)
  const resource = useResource<Course[]>('/courses?' + query.toString(), revision + retry)
  const hasFilters = Boolean(search || semester || status)

  return <section className="course-page">
    {archived && <WorkspaceLink className="course-back" href={coursesPath}><ArrowLeft size={15} /> My courses</WorkspaceLink>}
    <div className="course-page-head">
      <div><div className="section-kicker"><BookOpen size={15} /> Course management</div>
        <h1 id="workspace-title" tabIndex={-1}>{archived ? 'Archived courses' : 'My courses'}</h1>
        <p>{archived ? 'Open an archived course to view its records or restore it.' : 'Manage your course offerings, weekly topics, and learning objectives.'}</p>
      </div>
      <div className="course-actions">
        {!archived && <WorkspaceLink className="button secondary-button" href={coursesPath + '/archived'}><Archive size={16} /> Archived courses</WorkspaceLink>}
        <WorkspaceLink className="button primary-button" href={coursesPath + '/new'}><Plus size={16} /> Create a course</WorkspaceLink>
      </div>
    </div>
    <div className="panel course-panel">
      <div className="course-filters">
        <label className="course-field filter-search"><span>Search courses</span>
          <span className="course-search-input"><Search size={16} /><input type="search" value={input} onChange={event => updateWorkspaceQuery({ q: event.target.value }, true)} maxLength={120} placeholder="Course name or code" /></span>
        </label>
        <div className="course-field"><label htmlFor="course-semester-filter">Semester</label><select id="course-semester-filter" value={semester} onChange={event => updateWorkspaceQuery({ semester: event.target.value })}>
          <option value="">All semesters</option>{semesters.map(option => <option key={option}>{option}</option>)}
        </select></div>
        {!archived && <div className="course-field"><label htmlFor="course-status-filter">Status</label><select id="course-status-filter" value={status} onChange={event => updateWorkspaceQuery({ status: event.target.value })}>
          <option value="">All statuses</option><option value="active">Active</option><option value="archived">Archived</option>
        </select></div>}
      </div>
      {resource.state === 'loading' ? <p className="course-empty" role="status">Loading your courses…</p>
        : resource.state === 'error' ? <div className="course-empty" role="alert">{resource.message} <button className="plain-button" onClick={() => setRetry(current => current + 1)}>Try again</button></div>
        : resource.data.length ? <ul className="course-list" aria-label={archived ? 'Archived courses' : 'Your courses'}>
          {resource.data.map(course => <li key={course.id}>
            <WorkspaceLink className="course-row" href={coursePath(course.id)} aria-label={`View ${course.name}, ${course.code}, ${course.semester}, ${course.academic_year}`}>
              <span className="course-row-icon"><BookOpen size={18} /></span>
              <span className="course-row-copy"><strong>{course.name}</strong><span>{course.code} · {course.semester} · {course.academic_year}</span></span>
              <CourseStatusPill status={course.status} /><ChevronRight size={17} />
            </WorkspaceLink>
          </li>)}
        </ul> : <div className="course-empty">
          <strong>{hasFilters ? 'No courses match these filters.' : archived ? 'No archived courses yet.' : 'No courses yet.'}</strong>
          {hasFilters && <button type="button" className="plain-button" onClick={() => updateWorkspaceQuery({ q: '', semester: '', status: '' })}>Clear filters</button>}
        </div>}
    </div>
  </section>
}

type PlanView = 'overview' | 'topics' | 'objectives' | 'students'
type ArchiveTarget = { name: string; url: string; archived: boolean; type: 'course' | 'topic' | 'learning objective' }
const planViews = [{ key: 'overview', label: 'Overview' }, { key: 'topics', label: 'Weekly topics' }, { key: 'objectives', label: 'Learning objectives' }, { key: 'students', label: 'Students' }] as const

export function CoursePage({ courseId, csrf, revision, onChange, onSelect }: {
  courseId: string
  csrf: string
  revision: number
  onChange: (message: string) => void
  onSelect: (id: string) => void
}) {
  const requested = useWorkspaceQuery().get('view')
  const view: PlanView = requested === 'topics' || requested === 'objectives' || requested === 'students' ? requested : 'overview'
  const [includeArchived, setIncludeArchived] = useState(false)
  const [editor, setEditor] = useState<ItemEditor | null>(null)
  const [confirmation, setConfirmation] = useState<ArchiveTarget | null>(null)
  const [retry, setRetry] = useState(0)
  const resource = useResource<CourseDetail>('/courses/' + courseId, revision + retry)
  const course = resource.state === 'ready' ? resource.data : undefined
  const active = course?.status === 'active'

  function finish(message: string) {
    setConfirmation(null)
    setEditor(null)
    onChange(message)
  }

  function changeView(next: PlanView) {
    updateWorkspaceQuery({ view: next === 'overview' ? '' : next })
    setIncludeArchived(false)
  }

  return <section className="course-page">
    <WorkspaceLink className="course-back" href={coursesPath}><ArrowLeft size={15} /> My courses</WorkspaceLink>
    <div className="course-page-head">
      <div><div className="section-kicker"><BookOpen size={15} /> {course?.code ?? 'Course details'}</div>
        <h1 id="workspace-title" tabIndex={-1}>{course?.name ?? 'Course details'}</h1>
        {course && <div className="course-meta"><span><CalendarDays size={15} /> {course.semester} · {course.academic_year}</span><CourseStatusPill status={course.status} /></div>}
      </div>
      {course && <div className="course-actions">
        <WorkspaceLink className="button secondary-button" href={materialsFor(course.id)}>Learning materials <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
        {active && <WorkspaceLink className="button secondary-button" href={coursePath(course.id) + '/edit'}><Pencil size={15} /> Edit course</WorkspaceLink>}
        <button type="button" className="button secondary-button" onClick={() => setConfirmation({ name: course.name, url: '/' + course.id, archived: !active, type: 'course' })}>
          {active ? <><Archive size={16} /> Archive course</> : <><RotateCcw size={16} /> Restore course</>}
        </button>
      </div>}
    </div>
    {resource.state === 'loading' && <p className="course-notice" role="status">Loading course…</p>}
    {resource.state === 'error' && <div className="course-error" role="alert">{resource.message} <button className="plain-button" type="button" onClick={() => setRetry(current => current + 1)}>Try again</button></div>}
    {course && <>
      {!active && <p className="course-notice">This course is archived. Restore it to edit course information, topics, or objectives.</p>}
      <div className="segmented plan-views" role="group" aria-label="Course detail views">
        {planViews.map(item => <button key={item.key} type="button" aria-pressed={view === item.key} onClick={() => changeView(item.key)}>{item.label}</button>)}
      </div>
      {view === 'overview' ? <div className="dashboard-pair dashboard-secondary">
        <div className="panel course-panel course-summary"><h2>Course description</h2><p>{course.description || 'No course description has been added.'}</p>
          {active && <WorkspaceLink className="text-link" href="/lecturer" onClick={() => onSelect(course.id)}>Open in dashboard <ArrowUpRight size={15} /></WorkspaceLink>}
        </div>
        <div className="panel course-panel course-summary"><h2>Course plan</h2>
          <button className="plan-link" type="button" onClick={() => changeView('topics')}><CalendarDays size={18} /> {planCount(course.topics, 'weekly topic')} <ChevronRight size={16} /></button>
          <button className="plan-link" type="button" onClick={() => changeView('objectives')}><ListChecks size={18} /> {planCount(course.objectives, 'learning objective')} <ChevronRight size={16} /></button>
          <WorkspaceLink className="plan-link" href={missionsFor(course.id)}><ClipboardList size={18} aria-hidden="true" /> Learning missions <ChevronRight size={16} aria-hidden="true" /></WorkspaceLink>
          <WorkspaceLink className="plan-link" href={policiesFor(course.id)}><ShieldCheck size={18} aria-hidden="true" /> Academic policies <ChevronRight size={16} aria-hidden="true" /></WorkspaceLink>
        </div>
      </div> : view === 'students' ? <CourseRoster course={course} csrf={csrf} /> : <section className="panel course-panel">
        <div className="course-plan-head"><h2>{view === 'topics' ? 'Weekly topics' : 'Learning objectives'}</h2>
          {active && <button className="button primary-button" type="button" onClick={() => setEditor({ type: view === 'topics' ? 'topic' : 'objective' })}>
            <Plus size={16} /> {view === 'topics' ? 'Add weekly topic' : 'Add learning objective'}
          </button>}
        </div>
        <label className="archive-checkbox"><input type="checkbox" checked={includeArchived} onChange={event => setIncludeArchived(event.target.checked)} /> Show archived items</label>
        <ul className="plan-items">
          {view === 'topics' ? course.topics.filter(item => includeArchived || !item.archived_at).map(item => <li key={item.id}>
            <div><span className="section-kicker">Week {item.week}</span><h3>{item.title}</h3>{item.content && <p>{item.content}</p>}</div>
            <div className="item-actions">{item.archived_at && <Pill>Archived</Pill>}
              <WorkspaceLink className="button secondary-button" href={materialsFor(course.id, item.id)} aria-label={`Materials for ${item.title}`}>Materials <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>
              {active && !item.archived_at && <button className="button secondary-button" type="button" onClick={() => setEditor({ type: 'topic', item })} aria-label={`Edit topic ${item.title}`}>Edit</button>}
              {active && <button className="button secondary-button" type="button" aria-label={`${item.archived_at ? 'Restore' : 'Archive'} topic ${item.title}`}
                onClick={() => setConfirmation({ type: 'topic', name: item.title, url: `/${course.id}/topics/${item.id}`, archived: !!item.archived_at })}>{item.archived_at ? 'Restore' : 'Archive'}</button>}
            </div>
          </li>) : course.objectives.filter(item => includeArchived || !item.archived_at).map(item => <li key={item.id}>
            <div><h3>{item.text}</h3></div>
            <div className="item-actions">{item.archived_at && <Pill>Archived</Pill>}
              {active && !item.archived_at && <button className="button secondary-button" type="button" onClick={() => setEditor({ type: 'objective', item })} aria-label={`Edit objective ${item.text}`}>Edit</button>}
              {active && <button className="button secondary-button" type="button" aria-label={`${item.archived_at ? 'Restore' : 'Archive'} objective ${item.text}`}
                onClick={() => setConfirmation({ type: 'learning objective', name: item.text, url: `/${course.id}/objectives/${item.id}`, archived: !!item.archived_at })}>{item.archived_at ? 'Restore' : 'Archive'}</button>}
            </div>
          </li>)}
        </ul>
        {(view === 'topics' ? course.topics : course.objectives).every(item => item.archived_at && !includeArchived) &&
          <p className="course-empty">{view === 'topics' ? 'No weekly topics to show.' : 'No learning objectives to show.'}</p>}
      </section>}
    </>}
    {course && editor && <CourseItemEditor editor={editor} courseId={course.id} csrf={csrf} close={() => setEditor(null)} onSaved={finish} />}
    {confirmation && <ConfirmCourseAction title={`${confirmation.archived ? 'Restore' : 'Archive'} ${confirmation.type}?`}
      description={confirmation.archived ? `“${confirmation.name}” will be available for editing again.` : `“${confirmation.name}” will be hidden from active views. You can restore it later.`}
      label={`${confirmation.archived ? 'Restore' : 'Archive'} ${confirmation.type}`} close={() => setConfirmation(null)}
      operation={async () => {
        await courseMutation(confirmation.url + (confirmation.archived ? '/restore' : '/archive'), csrf, 'POST')
        const type = confirmation.type[0].toUpperCase() + confirmation.type.slice(1)
        finish(`${type} ${confirmation.archived ? 'restored' : 'archived'}.`)
      }} />}
  </section>
}
