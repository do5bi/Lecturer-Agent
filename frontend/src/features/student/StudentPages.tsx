import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowRight, ArrowUpRight, BookOpen, ChevronRight, Download, ExternalLink, Sparkles } from 'lucide-react'
import { errorMessage } from '../../app/api'
import { useResource } from '../lecturer/courseApi'
import { fileSize } from '../lecturer/materialApi'
import { WorkspaceLink } from '../lecturer/routes'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import {
  coursePath, formatDate, materialFile, missionPath, writeStudent, type Course, type CourseDetail,
  type Dashboard, type Material, type Mission, type MissionDetail,
} from './api'

export function PageTitle({ title, detail, actions }: { title: string; detail?: ReactNode; actions?: ReactNode }) {
  return <PageHead id="student-title" title={title} detail={detail} actions={actions} />
}

/** Loads one address and hands the data to the page. `frame` names the section that holds the messages, where no section is around it yet. */
export function ResourcePage<T>({ path, top, frame, children }: { path: string; top?: ReactNode; frame?: string; children: (data: T) => ReactNode }) {
  const [retry, setRetry] = useState(0)
  const resource = useResource<T>(path, retry)
  if (resource.state === 'ready') return children(resource.data)
  const message = resource.state === 'loading' ? <p role="status">Loading…</p> : <div role="alert" className="course-error">
    <p>{resource.message}</p><button className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button>
  </div>
  return <>{top}{frame ? <Sheet title={frame}>{message}</Sheet> : message}</>
}

function LinkArrow({ href, children }: { href: string; children: ReactNode }) {
  return <WorkspaceLink className="button primary-button" href={href}>{children}<ArrowRight size={16} aria-hidden="true" /></WorkspaceLink>
}

/** The courses as large rows, the same as in the lecturer's course list. `action` says what a press does. */
export function Courses({ courses, action = 'Open course', part = '' }: { courses: Course[]; action?: string; part?: string }) {
  return courses.length ? <ul className="course-list">{courses.map(course => <li key={course.id}>
    <WorkspaceLink className="course-row" href={coursePath(course.id) + part} aria-label={`${action} ${course.code}, ${course.name}`}>
      <span className="course-row-icon"><BookOpen size={20} aria-hidden="true" /></span>
      <span className="course-row-copy"><strong>{course.name}</strong><span>{course.code} · {course.semester} · {course.academic_year}</span></span>
      <span /><ChevronRight size={18} aria-hidden="true" />
    </WorkspaceLink>
  </li>)}</ul> : <p>You do not have any active course enrollments yet.</p>
}

const missionLabels = { assigned: 'Assigned', in_progress: 'In progress', completed: 'Completed', cancelled: 'Cancelled' }
const stateTone = (state: Mission['state']) => state === 'completed' ? 'tone-good' : state === 'cancelled' ? 'tone-urgent' : 'tone-watch'

export function MissionList({ items }: { items: Mission[] }) {
  return items.length ? <ul className="student-rows">{items.map(item => <li key={item.id}>
    <div><WorkspaceLink className="student-link" href={missionPath(item)}>{item.title}</WorkspaceLink>
      <p>{item.state === 'completed' && item.completed_at ? 'Completed ' + formatDate(item.completed_at) : 'Due ' + formatDate(item.due_at)}</p></div>
    <span className={'pill ' + stateTone(item.state)}>{missionLabels[item.state]}</span>
  </li>)}</ul> : <p>No missions to show.</p>
}

function MaterialRow({ courseId, item }: { courseId: string; item: Material }) {
  return <li>
    <div><strong>{item.title}</strong><p>{item.description}</p><small>{item.original_filename} · {fileSize(item.size_bytes)}</small></div>
    <div className="student-actions">
      {item.file_type === 'pdf' && <a className="button secondary-button" href={materialFile(courseId, item.id, true)}
        target="_blank" rel="noopener noreferrer"><ExternalLink size={15} aria-hidden="true" /> Preview<span className="sr-only"> {item.title} in a new tab</span></a>}
      <a className="button secondary-button" href={materialFile(courseId, item.id)}><Download size={15} aria-hidden="true" /> Download<span className="sr-only"> {item.title}</span></a>
    </div>
  </li>
}

export function Materials({ courseId, items }: { courseId: string; items: Material[] }) {
  return items.length ? <ul className="student-rows">{items.map(item => <MaterialRow key={item.id} courseId={courseId} item={item} />)}</ul>
    : <p>No materials have been shared here.</p>
}

export function StudentDashboard({ name }: { name: string }) {
  const title = <PageTitle title={'Welcome, ' + name} detail="Your courses, missions and practice in one place." />
  return <ResourcePage<Dashboard> path="/student/dashboard" top={title} frame="Your next step">{data => {
    const upcoming = data.upcoming_missions
    const recent = data.missions.filter(item => item.state === 'completed' || item.state === 'cancelled').slice(0, 4)
    const next = upcoming[0]
    const agentCourse = next?.course_id ?? data.courses[0]?.id
    const counts = [['Pending missions', data.pending], ['Completed missions', data.completed], ['Practice attempts', data.practice_attempts]] as const
    return <>
      {title}
      <Sheet className="sheet-tiles" title={next ? 'Continue with ' + next.title : 'Plan your next study session'}
        note={next ? 'Due ' + formatDate(next.due_at) : 'Open an enrolled course to review its weekly topics and learning materials.'}
        actions={agentCourse && <>
          <LinkArrow href={next ? missionPath(next) : coursePath(agentCourse)}>{next ? 'Open mission' : 'Review course'}</LinkArrow>
          <WorkspaceLink className="button secondary-button" href={coursePath(agentCourse) + '/agent'}><Sparkles size={16} aria-hidden="true" /> Personal Agent</WorkspaceLink>
        </>}>
        <dl className="tiles">
          {counts.map(([label, value]) => <div className="tile" key={label}><dt className="tile-label">{label}</dt><dd className="tile-value">{value}</dd></div>)}
          <div className="tile"><dt><WorkspaceLink className="tile-label" href="/student/courses">Enrolled courses <ArrowUpRight size={17} aria-hidden="true" /></WorkspaceLink></dt><dd className="tile-value">{data.courses.length}</dd></div>
        </dl>
      </Sheet>
      <Sheet title="Your courses" note="Open a course to study its topics, missions and materials."><Courses courses={data.courses} /></Sheet>
      <Sheet title="Recent learning materials" note="The files your lecturers shared most recently.">{data.recent_materials.length
        ? <ul className="student-rows">{data.recent_materials.map(([key, item]) => <MaterialRow key={item.id} courseId={key} item={item} />)}</ul>
        : <p>No materials have been shared yet.</p>}</Sheet>
      <Sheet title="Your missions" note="The deadlines ahead of you, and what changed recently." actions={<LinkArrow href="/student/progress">View progress</LinkArrow>}>
        <div className="student-mission-summary">
          <h3 className="card-title">Upcoming missions</h3>
          {upcoming.length ? <MissionList items={upcoming.slice(0, 5)} /> : <p>No upcoming deadlines.</p>}
          {recent.length > 0 && <><h3 className="card-title">Recent mission updates</h3><MissionList items={recent} /></>}
        </div>
      </Sheet>
    </>
  }}</ResourcePage>
}

export function CourseLearning({ course }: { course: CourseDetail }) {
  return <>
    <Sheet title="Weekly topics" note={course.description || undefined}>
      {course.topics.length ? <ul className="student-topics">{course.topics.map(topic => <li key={topic.id}>
        <details><summary><BookOpen size={16} aria-hidden="true" /> Week {topic.week} · {topic.title}</summary>
          {topic.content && <p className="student-copy">{topic.content}</p>}
          {course.materials.some(item => item.topic_id === topic.id) && <Materials courseId={course.id} items={course.materials.filter(item => item.topic_id === topic.id)} />}
        </details>
      </li>)}</ul> : <p>No weekly topics are available.</p>}
    </Sheet>
    <Sheet title="Learning objectives" note="What you should be able to do after this course.">{course.objectives.length
      ? <ul className="student-bullets">{course.objectives.map((item, index) => <li key={index}>{item}</li>)}</ul>
      : <p>No learning objectives are available.</p>}</Sheet>
    <Sheet title="Shared materials" note="Files your lecturer shared with this course."><Materials courseId={course.id} items={course.materials} /></Sheet>
  </>
}

export function MissionActivity({ initial, csrf }: { initial: MissionDetail; csrf: string }) {
  const [item, setItem] = useState(initial)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const writing = useRef(false)
  const overdue = Date.parse(item.due_at) <= Date.now()

  async function update(action: 'start' | 'submit', response?: string) {
    if (writing.current) return
    writing.current = true
    setBusy(true)
    setError('')
    try {
      const result = await writeStudent<MissionDetail>(missionPath(item) + '/' + action, csrf, 'POST', response === undefined ? undefined : { response })
      setItem(result)
      setNotice(action === 'start' ? 'Mission started.' : 'Response submitted.')
    } catch (failure) { setError(errorMessage(failure)) }
    finally { writing.current = false; setBusy(false) }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    void update('submit', String(fields.get('response')))
  }

  return <>
    <PageTitle title={item.title} detail={<><span className={'pill ' + stateTone(item.state)}>{missionLabels[item.state]}</span><span>Due {formatDate(item.due_at)}</span></>} />
    <Sheet title="Your assignment" note="Complete the instructions and submit a written response by the deadline.">
      {item.description && <p className="student-copy">{item.description}</p>}
      <p className="student-copy">{item.instructions}</p>
      {item.objectives.length > 0 && <ul className="student-bullets">{item.objectives.map((objective, index) => <li key={index}>{objective}</li>)}</ul>}
    </Sheet>
    {item.materials.length > 0 && <Sheet title="Mission resources" note="Files that help with this mission."><Materials courseId={item.course_id} items={item.materials} /></Sheet>}
    <Sheet title="Your response">
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert" className="course-error">{error}</p>}
      {item.state === 'cancelled' && <p>The lecturer cancelled this mission. Submissions are closed.</p>}
      {item.state === 'completed' && <p className="student-copy">{item.submission}</p>}
      {overdue && (item.state === 'assigned' || item.state === 'in_progress') && <p>The submission deadline has passed.</p>}
      {!overdue && item.state === 'assigned' &&
        <button className="button primary-button" disabled={busy} onClick={() => void update('start')}>{busy ? 'Starting…' : 'Start mission'}</button>}
      {!overdue && item.state === 'in_progress' && <form className="course-form" onSubmit={submit}>
        <label className="course-field"><span>Written response</span><textarea name="response" maxLength={12000} rows={6} required /></label>
        <button className="button primary-button" disabled={busy}>{busy ? 'Submitting…' : 'Submit response'}</button>
      </form>}
    </Sheet>
  </>
}
