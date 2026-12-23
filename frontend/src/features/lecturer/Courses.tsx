import { useEffect, useState } from 'react'
import { Archive, ArrowUpRight, BookOpen, ChevronRight, ClipboardList, Plus, RotateCcw, Search, ShieldCheck } from 'lucide-react'
import { courseMutation, planCount, semesters, useResource, type Course, type CourseDetail, type CourseStatus } from './courseApi'
import { ConfirmCourseAction, CourseFacts, CourseItemEditor, coursePath, coursesPath, type ItemEditor } from './CourseForms'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Pill } from './ui'
import { materialsFor } from './materialApi'
import { missionsFor } from './missionApi'
import { policiesFor } from './policyApi'
import { CourseRoster } from './Students'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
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

  return <>
    <PageHead title={archived ? 'Archived courses' : 'My courses'}
      detail={archived ? 'Open an archived course to view its records or restore it.' : 'Manage your course offerings, weekly topics, and learning objectives.'}
      actions={<>
        {!archived && <WorkspaceLink className="button secondary-button" href={coursesPath + '/archived'}><Archive size={16} aria-hidden="true" /> Archived courses</WorkspaceLink>}
        <WorkspaceLink className="button primary-button" href={coursesPath + '/new'}><Plus size={16} aria-hidden="true" /> Create a course</WorkspaceLink>
      </>} />
    <Sheet title="Find a course" aside={<div className="sheet-controls">
      <label className="course-field filter-search"><span>Search courses</span>
        <span className="course-search-input"><Search size={16} aria-hidden="true" /><input type="search" value={input} onChange={event => updateWorkspaceQuery({ q: event.target.value }, true)} maxLength={120} placeholder="Course name or code" /></span>
      </label>
      <div className="course-field"><label htmlFor="course-semester-filter">Semester</label><select id="course-semester-filter" value={semester} onChange={event => updateWorkspaceQuery({ semester: event.target.value })}>
        <option value="">All semesters</option>{semesters.map(option => <option key={option}>{option}</option>)}
      </select></div>
      {!archived && <div className="course-field"><label htmlFor="course-status-filter">Status</label><select id="course-status-filter" value={status} onChange={event => updateWorkspaceQuery({ status: event.target.value })}>
        <option value="">All statuses</option><option value="active">Active</option><option value="archived">Archived</option>
      </select></div>}
    </div>}>
      {resource.state === 'loading' ? <p role="status">Loading your courses…</p>
        : resource.state === 'error' ? <p className="course-error" role="alert">{resource.message} <button className="plain-button" onClick={() => setRetry(current => current + 1)}>Try again</button></p>
        : resource.data.length ? <ul className="course-list" aria-label={archived ? 'Archived courses' : 'Your courses'}>
          {resource.data.map(course => <li key={course.id}>
            <WorkspaceLink className="course-row" href={coursePath(course.id)} aria-label={`View ${course.name}, ${course.code}, ${course.semester}, ${course.academic_year}`}>
              <span className="course-row-icon"><BookOpen size={20} aria-hidden="true" /></span>
              <span className="course-row-copy"><strong>{course.name}</strong><span>{course.code} · {course.semester} · {course.academic_year}</span></span>
              <CourseStatusPill status={course.status} /><ChevronRight size={18} aria-hidden="true" />
            </WorkspaceLink>
          </li>)}
        </ul> : <p>
          {hasFilters ? 'No courses match these filters.' : archived ? 'No archived courses yet.' : 'No courses yet.'}
          {hasFilters && <> <button type="button" className="plain-button" onClick={() => updateWorkspaceQuery({ q: '', semester: '', status: '' })}>Clear filters</button></>}
        </p>}
    </Sheet>
  </>
}

type PlanView = 'overview' | 'topics' | 'objectives' | 'students'
type ArchiveTarget = { name: string; url: string; archived: boolean; type: 'course' | 'topic' | 'learning objective' }
const planTitles: Record<PlanView, string> = { overview: 'About this course', topics: 'Weekly topics', objectives: 'Learning objectives', students: 'Course roster' }

export function CoursePage({ courseId, known, csrf, revision, onChange, onSelect }: {
  courseId: string
  known?: Course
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
  const shown = course ?? known
  useEffect(() => { setIncludeArchived(false) }, [view])

  function finish(message: string) {
    setConfirmation(null)
    setEditor(null)
    onChange(message)
  }

  const count = (items: { archived_at: string | null }[]) => items.filter(item => !item.archived_at).length
  const locked = 'This course is archived. Restore it to edit course information, topics, or objectives.'

  return <>
    <PageHead title={shown?.name ?? 'Course details'} detail={shown && <CourseFacts course={shown} />} actions={course && <>
      <WorkspaceLink className="button secondary-button" href={materialsFor(course.id)}>Learning materials <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
      <button type="button" className="button secondary-button" onClick={() => setConfirmation({ name: course.name, url: '/' + course.id, archived: !active, type: 'course' })}>
        {active ? <><Archive size={16} aria-hidden="true" /> Archive course</> : <><RotateCcw size={16} aria-hidden="true" /> Restore course</>}
      </button>
    </>} />
    {!course ? <Sheet title={planTitles[view]}>
      {resource.state === 'error' ? <p className="course-error" role="alert">{resource.message} <button className="plain-button" type="button" onClick={() => setRetry(current => current + 1)}>Try again</button></p>
        : <p role="status">Loading course…</p>}
    </Sheet> : view === 'overview' ? <Sheet className="sheet-tiles" title={planTitles.overview} note={course.description || 'No course description has been added.'}
      actions={active && <WorkspaceLink className="button primary-button" href="/lecturer" onClick={() => onSelect(course.id)}>Open in dashboard <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>}
      aside={!active && <p className="course-notice">{locked}</p>}>
      <div className="tiles">
        <WorkspaceLink className="tile" href={coursePath(course.id) + '?view=topics'} aria-label={planCount(course.topics, 'weekly topic')}>
          <span className="tile-label">Weekly topics <ArrowUpRight size={17} aria-hidden="true" /></span><span className="tile-value">{count(course.topics)}</span></WorkspaceLink>
        <WorkspaceLink className="tile" href={coursePath(course.id) + '?view=objectives'} aria-label={planCount(course.objectives, 'learning objective')}>
          <span className="tile-label">Learning objectives <ArrowUpRight size={17} aria-hidden="true" /></span><span className="tile-value">{count(course.objectives)}</span></WorkspaceLink>
        <WorkspaceLink className="tile" href={missionsFor(course.id)}><span className="tile-label">Learning missions <ArrowUpRight size={17} aria-hidden="true" /></span><ClipboardList className="tile-icon" aria-hidden="true" /></WorkspaceLink>
        <WorkspaceLink className="tile" href={policiesFor(course.id)}><span className="tile-label">Academic policies <ArrowUpRight size={17} aria-hidden="true" /></span><ShieldCheck className="tile-icon" aria-hidden="true" /></WorkspaceLink>
      </div>
    </Sheet> : view === 'students' ? <CourseRoster course={course} csrf={csrf} /> : <Sheet title={planTitles[view]}
      note={!active ? locked : view === 'topics' ? 'What this course covers, week by week.' : 'What students should be able to do after this course.'}
      actions={active && <button className="button primary-button" type="button" onClick={() => setEditor({ type: view === 'topics' ? 'topic' : 'objective' })}>
        <Plus size={16} aria-hidden="true" /> {view === 'topics' ? 'Add weekly topic' : 'Add learning objective'}
      </button>}
      aside={<label className="archive-checkbox"><input type="checkbox" checked={includeArchived} onChange={event => setIncludeArchived(event.target.checked)} /> Show archived items</label>}>
      {(view === 'topics' ? course.topics : course.objectives).every(item => item.archived_at && !includeArchived)
        ? <p>{view === 'topics' ? 'No weekly topics to show.' : 'No learning objectives to show.'}</p>
        : <ul className="plan-items">
          {view === 'topics' ? course.topics.filter(item => includeArchived || !item.archived_at).map(item => <li key={item.id}>
            <div><span className="plan-week">Week {item.week}</span><h3>{item.title}</h3>{item.content && <p>{item.content}</p>}</div>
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
        </ul>}
    </Sheet>}
    {course && editor && <CourseItemEditor editor={editor} courseId={course.id} csrf={csrf} close={() => setEditor(null)} onSaved={finish} />}
    {confirmation && <ConfirmCourseAction title={`${confirmation.archived ? 'Restore' : 'Archive'} ${confirmation.type}?`}
      description={confirmation.archived ? `“${confirmation.name}” will be available for editing again.` : `“${confirmation.name}” will be hidden from active views. You can restore it later.`}
      label={`${confirmation.archived ? 'Restore' : 'Archive'} ${confirmation.type}`} close={() => setConfirmation(null)}
      operation={async () => {
        await courseMutation(confirmation.url + (confirmation.archived ? '/restore' : '/archive'), csrf, 'POST')
        const type = confirmation.type[0].toUpperCase() + confirmation.type.slice(1)
        finish(`${type} ${confirmation.archived ? 'restored' : 'archived'}.`)
      }} />}
  </>
}
