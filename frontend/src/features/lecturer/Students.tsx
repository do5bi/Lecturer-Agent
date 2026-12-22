import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, ArrowUpRight, ChevronRight, Search, UserPlus } from 'lucide-react'
import { ConfirmCourseAction, coursePath, Field, useSubmission } from './CourseForms'
import { useResource, type Course } from './courseApi'
import { analyticsFor } from '../analytics/analyticsApi'
import { missionsFor } from './missionApi'
import { enrollFor, enrollPath, enrollmentRequest, profilePath, studentsFor, studentsPath,
  type Candidate, type Enrollment, type StudentProfileData } from './enrollmentApi'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Pill } from './ui'
import './students.css'

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const historyFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const historyLabels = { enrolled: 'Enrolled in course', removed: 'Removed from course', restored: 'Enrollment restored' }

function EnrollmentBadge({ status }: { status: Enrollment['status'] }) {
  return <Pill tone={status === 'active' ? 'good' : 'neutral'}>{status === 'active' ? 'Active' : 'Removed'}</Pill>
}

function EnrollmentAction({ item, csrf, onChange }: { item: Enrollment; csrf: string; onChange: (message: string) => void }) {
  const [confirm, setConfirm] = useState(false)
  const removing = item.status === 'active'
  const label = removing ? 'Remove enrollment' : 'Restore enrollment'
  if (item.course_status === 'archived') return null
  return <>
    <button type="button" className={`roster-action${removing ? ' roster-remove' : ''}`} aria-label={`${label} for ${item.student.display_name}`}
      onClick={() => setConfirm(true)}>{label}</button>
    {confirm && <ConfirmCourseAction title={label + '?'} label={label} close={() => setConfirm(false)}
      description={removing ? `Remove ${item.student.display_name} from ${item.course_code}? The student account and enrollment history will be kept.`
        : `Restore ${item.student.display_name}’s enrollment in ${item.course_code}?`}
      operation={async () => {
        await enrollmentRequest('/' + item.id + (removing ? '/remove' : '/restore'), csrf)
        setConfirm(false)
        onChange(removing ? 'Enrollment removed.' : 'Enrollment restored.')
      }} />}
  </>
}

function Roster({ query, csrf, courseOnly, empty }: {
  query: string; csrf: string; courseOnly?: boolean; empty: string
}) {
  const [revision, setRevision] = useState(0)
  const [message, setMessage] = useState('')
  const data = useResource<Enrollment[]>('/enrollments?' + query, revision)
  const statusMessage = useRef<HTMLParagraphElement>(null)
  useEffect(() => { if (message) statusMessage.current?.focus() }, [message, revision])
  return <div className="roster">
    {message && <p className="course-notice" role="status" ref={statusMessage} tabIndex={-1}>{message}</p>}
    {data.state === 'loading' ? <p className="roster-empty" role="status">Loading students…</p>
      : data.state === 'error' ? <p className="course-error" role="alert">{data.message} <button className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>
      : <>
        <p className="roster-result" role="status">{data.data.length} {data.data.length === 1 ? 'enrollment' : 'enrollments'}</p>
        {data.data.length ? <ul aria-label={courseOnly ? 'Course enrollments' : 'Student enrollments'}>{data.data.map(item => (
          <li className={`roster-row${courseOnly ? ' roster-row-course' : ''}`} key={item.id}>
            <div className="roster-identity">
              <WorkspaceLink href={profilePath(item.id)} className="roster-name"
                aria-label={`View profile for ${item.student.display_name} in ${item.course_code}`}>
                {item.student.display_name} <ChevronRight size={15} aria-hidden="true" />
              </WorkspaceLink>
              <span>{item.student.email}</span>
            </div>
            {!courseOnly && <div className="roster-course"><strong>{item.course_code}</strong><span>{item.course_name}</span></div>}
            <div className="roster-enrollment"><EnrollmentBadge status={item.status} />
              <time dateTime={item.enrolled_at}>Enrolled {dateFormat.format(new Date(item.enrolled_at))}</time>
            </div>
            <EnrollmentAction item={item} csrf={csrf} onChange={text => {
              setMessage(text)
              setRevision(value => value + 1)
            }} />
          </li>
        ))}</ul> : <p className="roster-empty">{empty}</p>}
      </>}
  </div>
}

export function StudentDirectory({ courses, loading, error, retry, csrf }: {
  courses: Course[]; loading: boolean; error: string; retry: () => void; csrf: string
}) {
  const params = useWorkspaceQuery()
  const courseId = params.get('course_id') ?? ''
  const selected = courses.find(course => course.id === courseId)
  const statusParam = params.get('status')
  const status = statusParam === 'active' || statusParam === 'removed' ? statusParam : ''
  const input = (params.get('q') ?? '').slice(0, 120)
  const [search, setSearch] = useState(input.trim())
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 180)
    return () => window.clearTimeout(timer)
  }, [input])
  const query = new URLSearchParams()
  if (courseId) query.set('course_id', courseId)
  if (status) query.set('status', status)
  if (search) query.set('q', search)
  const filtered = Boolean(courseId || status || input)
  return <section className="student-page">
    <header className="student-page-head">
      <h1 id="workspace-title" tabIndex={-1}>Students</h1>
      {selected?.status !== 'archived' && <WorkspaceLink className="button primary-button" href={selected ? enrollFor(selected.id) : enrollPath}>
        <UserPlus size={16} aria-hidden="true" /> Enroll student
      </WorkspaceLink>}
    </header>
    <div className="roster-filters" role="group" aria-label="Filter students">
      <label className="course-field"><span>Search name or email</span><span className="course-search-input"><Search size={16} aria-hidden="true" />
        <input type="search" value={input} maxLength={120} onChange={event => updateWorkspaceQuery({ q: event.target.value }, true)} />
      </span></label>
      <Field label="Course">
        <select disabled={loading || !!error} value={courseId} onChange={event => updateWorkspaceQuery({ course_id: event.target.value })}>
          <option value="">All courses</option>
          {courses.map(course => <option key={course.id} value={course.id}>{course.code} · {course.name}{course.status === 'archived' ? ' (archived)' : ''}</option>)}
        </select>
      </Field>
      <Field label="Enrollment status">
        <select value={status} onChange={event => updateWorkspaceQuery({ status: event.target.value })}>
          <option value="">All statuses</option><option value="active">Active</option><option value="removed">Removed</option>
        </select>
      </Field>
    </div>
    {error && <p className="course-error" role="alert">{error} <button className="plain-button" onClick={retry}>Try again</button></p>}
    {filtered && <button className="plain-button roster-clear" onClick={() => updateWorkspaceQuery({ course_id: '', status: '', q: '' })}>Clear filters</button>}
    <Roster query={query.toString()} csrf={csrf} empty={filtered ? 'No enrollments match these filters.' : 'No enrollments yet. Enroll a student to start a course roster.'} />
  </section>
}

export function CourseRoster({ course, csrf }: { course: Course; csrf: string }) {
  return <section className="course-roster" aria-labelledby="course-roster-title">
    <div className="course-plan-head">
      <h2 id="course-roster-title">Course roster</h2>
      {course.status === 'active' && <WorkspaceLink className="button primary-button" href={enrollFor(course.id)}><UserPlus size={16} aria-hidden="true" /> Enroll student</WorkspaceLink>}
    </div>
    {course.status === 'archived' && <p className="course-notice">Restore this course to change its enrollments.</p>}
    <Roster query={new URLSearchParams({ course_id: course.id }).toString()} csrf={csrf} courseOnly empty="No students are enrolled in this course." />
  </section>
}

export function StudentProfile({ id, csrf }: { id: string; csrf: string }) {
  const [revision, setRevision] = useState(0)
  const [message, setMessage] = useState('')
  const resource = useResource<StudentProfileData>('/enrollments/' + id, revision)
  const statusMessage = useRef<HTMLParagraphElement>(null)
  useEffect(() => { if (message) statusMessage.current?.focus() }, [message, revision])
  const item = resource.state === 'ready' ? resource.data : null
  return <section className="student-page student-profile">
    <WorkspaceLink className="course-back" href={item ? studentsFor(item.course_id) : studentsPath}><ArrowLeft size={16} aria-hidden="true" /> Students</WorkspaceLink>
    <header className="student-page-head"><div>
      <h1 id="workspace-title" tabIndex={-1}>{item?.student.display_name ?? 'Student profile'}</h1>
      {item && <p>{item.student.email}</p>}
    </div>{item && <EnrollmentAction item={item} csrf={csrf} onChange={text => {
      setMessage(text)
      setRevision(value => value + 1)
    }} />}</header>
    {message && <p className="course-notice" role="status" ref={statusMessage} tabIndex={-1}>{message}</p>}
    {resource.state === 'loading' && <p role="status">Loading profile…</p>}
    {resource.state === 'error' && <p className="course-error" role="alert">{resource.message} <button className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>}
    {item && <>
      <dl className="profile-enrollment">
        <div><dt>Course</dt><dd><WorkspaceLink className="text-link" href={coursePath(item.course_id)}>{item.course_code} · {item.course_name} <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink></dd></div>
        <div><dt>Status</dt><dd><EnrollmentBadge status={item.status} /></dd></div>
        <div><dt>Enrolled on</dt><dd><time dateTime={item.enrolled_at}>{dateFormat.format(new Date(item.enrolled_at))}</time></dd></div>
        {item.removed_at && <div><dt>Removed on</dt><dd><time dateTime={item.removed_at}>{dateFormat.format(new Date(item.removed_at))}</time></dd></div>}
      </dl>
      {item.course_status === 'archived' && <p className="course-notice">Restore this course to change its enrollments.</p>}
      <div className="profile-sections">
        <section><h2>Learning objectives</h2>
          {item.objectives.length ? <ul className="profile-objectives">{item.objectives.map(objective => <li key={objective.id}>{objective.text}</li>)}</ul>
            : <p>No active objectives for this course.</p>}
        </section>
        <section><h2>Enrollment history</h2><ol className="profile-history">{item.history.map(event => (
          <li key={event.id}><span>{historyLabels[event.action]}</span>
            <time dateTime={event.occurred_at}>{historyFormat.format(new Date(event.occurred_at))}</time>
          </li>
        ))}</ol></section>
        <section><h2>Learning record</h2>
          <dl className="profile-availability">
            <div><dt>Learning estimates</dt><dd>Never shown by name. See class estimates in <WorkspaceLink className="text-link" href={analyticsFor(item.course_id)}>Learning Analytics</WorkspaceLink>.</dd></div>
            <div><dt>Assigned missions</dt><dd>Open a published mission in <WorkspaceLink className="text-link" href={missionsFor(item.course_id, 'published')}>Learning Missions</WorkspaceLink> to see each student’s status.</dd></div>
            <div><dt>Personal AI Agent</dt><dd>Conversations are private to the student.</dd></div>
          </dl>
        </section>
      </div>
    </>}
  </section>
}

function EnrollForm({ courses, csrf, preferredId, onEnrolled }: {
  courses: Course[]; csrf: string; preferredId: string; onEnrolled: (item: Enrollment) => void
}) {
  const [courseId, setCourseId] = useState(() => courses.some(course => course.id === preferredId) ? preferredId : '')
  const [email, setEmail] = useState('')
  const [candidate, setCandidate] = useState<Candidate | null>(null)
  const lookup = useSubmission()
  const save = useSubmission()
  const candidateHeading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { if (candidate) candidateHeading.current?.focus() }, [candidate])
  const course = courses.find(item => item.id === courseId)

  function find(event: FormEvent) {
    event.preventDefault()
    setCandidate(null)
    void lookup.run(async () => setCandidate(await enrollmentRequest<Candidate>('/lookup', csrf, { course_id: courseId, email })))
  }

  return <>
    <form className="course-form enroll-form" onSubmit={find} onChange={lookup.editField}>
      <fieldset disabled={lookup.busy || save.busy}>
        <Field label="Course" issue={lookup.issues.course_id}>
          <select name="course_id" required value={courseId} aria-invalid={!!lookup.issues.course_id} onChange={event => { setCourseId(event.target.value); setCandidate(null) }}>
            <option value="">Choose a course</option>
            {courses.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
          </select>
        </Field>
        <Field label="Student email" issue={lookup.issues.email} hint="Enter the exact email of an existing student account.">
          <input name="email" type="email" required maxLength={254} aria-invalid={!!lookup.issues.email} autoComplete="off" value={email} onChange={event => { setEmail(event.target.value); setCandidate(null) }} />
        </Field>
        <button type="submit" className="button secondary-button" disabled={!courseId}>{lookup.busy ? 'Looking up…' : 'Find student'}</button>
      </fieldset>
    </form>
    {lookup.error && <p className="course-error" role="alert">{lookup.error}</p>}
    {candidate && course && <section className="enrollment-review" aria-labelledby="enrollment-review-title">
      <h2 id="enrollment-review-title" ref={candidateHeading} tabIndex={-1}>{candidate.student.display_name}</h2><p>{candidate.student.email}</p>
      {candidate.enrollment_id
        ? <><p>{candidate.enrollment_status === 'active' ? 'This student is already enrolled.' : 'This student has a removed enrollment.'}</p>
          <WorkspaceLink className="text-link" href={profilePath(candidate.enrollment_id)}>Open existing enrollment <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink></>
        : <><p>Enroll in {course.code} · {course.name}</p>
          <button type="button" className="button primary-button" disabled={save.busy} onClick={() => void save.run(async () => {
            onEnrolled(await enrollmentRequest<Enrollment>('', csrf, { course_id: course.id, student_id: candidate.student.id }))
          })}>{save.busy ? 'Enrolling…' : 'Confirm enrollment'}</button></>}
      {save.error && <p className="course-error" role="alert">{save.error}</p>}
    </section>}
  </>
}

export function StudentEnrollment({ courses, loading, error, retry, csrf, onEnrolled }: {
  courses: Course[]; loading: boolean; error: string; retry: () => void; csrf: string; onEnrolled: (item: Enrollment) => void
}) {
  const preferredId = useWorkspaceQuery().get('course_id') ?? ''
  const active = courses.filter(item => item.status === 'active')
  return <section className="student-page student-enroll">
    <WorkspaceLink className="course-back" href={preferredId ? studentsFor(preferredId) : studentsPath}><ArrowLeft size={16} aria-hidden="true" /> Students</WorkspaceLink>
    <header className="student-page-head"><h1 id="workspace-title" tabIndex={-1}>Enroll student</h1></header>
    {loading ? <p role="status">Loading courses…</p>
      : error ? <p className="course-error" role="alert">{error} <button className="plain-button" onClick={retry}>Try again</button></p>
      : !active.length ? <p className="course-notice">Create or restore a course to enroll students.</p>
      : <EnrollForm key={preferredId} courses={active} csrf={csrf} preferredId={preferredId} onEnrolled={onEnrolled} />}
  </section>
}
