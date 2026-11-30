import { useId, useState } from 'react'
import { ArrowUpRight, ChevronDown, ChevronRight, ClipboardList, FileText, Network, Sparkles } from 'lucide-react'
import { activity, concepts, demoSnapshot, missions, students } from './demo'
import { quickActions, updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Meter } from './ui'
import { coursePath, coursesPath } from './CourseForms'
import { planCount, useResource, type Course, type CourseDetail } from './courseApi'
import { TeachingDesk } from './TeachingDesk'
import { profilePath, studentsFor, type Enrollment } from './enrollmentApi'

export const activityIcons = { agent: Sparkles, mission: ClipboardList, material: FileText }

const conceptSignals = { good: 'Strength', watch: 'Developing', urgent: 'Needs reinforcement' }
const orderedConcepts = [...concepts].sort((left, right) => left.value - right.value)

function ProgressPanel() {
  const view = useWorkspaceQuery().get('progress') === 'students' ? 'students' : 'concepts'
  return (
    <section className="progress-panel" aria-labelledby="progress-title">
      <div className="progress-heading">
        <h2 id="progress-title">Learning progress</h2>
        <div className="segmented" role="group" aria-label="Progress view">
          <button type="button" aria-pressed={view === 'concepts'} onClick={() => updateWorkspaceQuery({ progress: '' })}>Concepts</button>
          <button type="button" aria-pressed={view === 'students'} onClick={() => updateWorkspaceQuery({ progress: 'students' })}>Students</button>
        </div>
      </div>
      {view === 'concepts' ? <ProgressRows /> : <p className="progress-note">No authorized student progress data is available for this course.</p>}
    </section>
  )
}

function ProgressRows() {
  const [selected, setSelected] = useState<string | null>(null)
  const detailId = useId()
  const data = orderedConcepts.map(concept => ({ label: concept.name, value: concept.value, tone: concept.tone, signal: conceptSignals[concept.tone], detail: concept.detail }))

  return <>
    <p className="progress-lead">Reinforce subnet masks first.</p>
    <p className="progress-note">Fictional practice estimates</p>
    <ul className="chart" aria-label="Estimated concept mastery">
      {data.map(item => (
        <li key={item.label}>
          <button className="chart-row" type="button" aria-expanded={selected === item.label}
            aria-controls={selected === item.label ? detailId : undefined}
            onClick={() => setSelected(selected === item.label ? null : item.label)}>
            <span className="chart-label">
              <span className="chart-label-copy"><span>{item.label}</span><small>{item.signal}</small></span>
              <span className="chart-value"><strong>{item.value}%</strong><ChevronDown size={15} aria-hidden="true" /></span>
            </span>
            <span aria-hidden="true"><Meter label={item.label} value={item.value} tone={item.tone} /></span>
          </button>
          {selected === item.label && <p id={detailId} className="chart-insight">{item.detail}</p>}
        </li>
      ))}
    </ul>
  </>
}


function Support({ course }: { course: Course }) {
  const [retry, setRetry] = useState(0)
  const query = new URLSearchParams({ course_id: course.id, status: 'active' })
  const roster = useResource<Enrollment[]>('/enrollments?' + query, retry)
  return <section className="section-panel dashboard-roster" id="student-support" aria-labelledby="support-title">
    <div className="section-heading">
      <h2 id="support-title">Student support</h2>
      <WorkspaceLink className="text-link" href={studentsFor(course.id)}>View roster <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
    </div>
    {roster.state === 'loading' ? <p role="status">Loading enrollment count…</p>
      : roster.state === 'error' ? <p role="alert">{roster.message} <button className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button></p>
      : <>
        <p className="dashboard-enrolled" role="status">{roster.data.length} {roster.data.length === 1 ? 'student' : 'students'} enrolled</p>
        <p className="progress-note">{roster.data.length ? 'Learning support has not been assessed.' : 'There are no active enrollments in this course.'}</p>
        <ul className="support-list">
          {roster.data.slice(0, 3).map(item => <li key={item.id}>
            <WorkspaceLink href={profilePath(item.id)} className="student-row">
              <strong>{item.student.display_name}</strong><ChevronRight className="row-arrow" size={15} aria-hidden="true" />
            </WorkspaceLink>
          </li>)}
        </ul>
      </>}
  </section>
}

function Missions() {
  return (
    <section className="section-panel" id="learning-missions" aria-labelledby="missions-title">
      <div className="section-heading">
        <h2 id="missions-title">Learning missions</h2>
        <WorkspaceLink className="text-link" href="/lecturer/missions">Missions preview <ArrowUpRight size={15} /></WorkspaceLink>
      </div>
      <p className="progress-note">Fictional mission activity</p>
      <ul className="mission-list">
        {missions.map(mission => <li key={mission.title} className="mission-row">
          <span className="row-copy"><strong>{mission.title}</strong><span><time dateTime={mission.date}>{mission.active ? 'Due ' : 'Closed '}{mission.deadline}</time></span></span>
          <span className="mission-completion">{mission.done}/{students.length} complete</span>
        </li>)}
      </ul>
    </section>
  )
}

export function Dashboard({ course, detail, loading, error, retry }: {
  course?: Course
  detail?: CourseDetail
  loading: boolean
  error: string
  retry: () => void
}) {
  if (!course) return <section className="course-page">
    <div className="course-page-head"><div><div className="section-kicker">Lecturer workspace</div>
      <h1 id="workspace-title" tabIndex={-1}>Teaching overview</h1><p>Choose an active course to view its teaching context.</p></div></div>
    <div className="panel course-panel course-summary">
      {loading ? <p role="status">Loading your courses…</p> : error
        ? <p className="course-error" role="alert">{error} <button className="plain-button" type="button" onClick={retry}>Try again</button></p>
        : <><h2>No active course</h2><p>Create a course or restore one from the archive.</p>
          <WorkspaceLink className="button primary-button" href={coursesPath + '/new'}>Create a course <ArrowUpRight size={15} /></WorkspaceLink></>}
    </div>
  </section>
  const term = `${course.semester} · ${course.academic_year}`
  if (course.id !== demoSnapshot.courseId) return <section className="course-page">
    <header className="page-intro">
      <div><p className="course-context"><Network size={15} /> {course.code} <span aria-hidden="true">/</span> {course.name}</p>
        <h1 id="workspace-title" tabIndex={-1}>Teaching overview</h1><p className="page-summary">{term}</p></div>
      <WorkspaceLink className="button primary-button" href={coursePath(course.id)}>Open course details <ArrowUpRight size={15} /></WorkspaceLink>
    </header>
    <div className="panel course-panel course-summary dashboard-course-panel">
      <h2>Course plan</h2>
      <p>{course.description || 'No course description has been added.'}</p>
      {detail && <p>{planCount(detail.topics, 'weekly topic')} · {planCount(detail.objectives, 'learning objective')}</p>}
      <WorkspaceLink className="text-link" href={coursesPath + '/new'}>Create a course <ArrowUpRight size={15} /></WorkspaceLink>
    </div>
    <Support course={course} />
    <div className="panel course-panel course-summary"><h2>Learning signals</h2><p>Learning analytics, mission activity, and AI recommendations are planned for later integrations.</p></div>
  </section>
  return <DemoDashboard course={course} />
}

function DemoDashboard({ course }: { course: Course }) {
  return (
    <div className="desk-page">
      <header className="desk-intro">
        <h1 id="workspace-title" tabIndex={-1}>Teaching Decision Desk</h1>
        <p className="desk-meta"><strong>{course.code} · Week {demoSnapshot.week}</strong><span>· Fictional demo</span></p>
        <WorkspaceLink className="text-link" href={coursePath(course.id)}>Course plan <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
      </header>
      <TeachingDesk />
      <div className="desk-secondary">
        <ProgressPanel />
        <div className="desk-followups">
          <Support course={course} />
          <Missions />
        </div>
      </div>
      <details className="desk-extras">
        <summary>Recent activity and shortcuts <ChevronDown size={17} aria-hidden="true" /></summary>
        <div className="desk-extras-content">
          <section aria-label="Recent activity">
            <ol className="activity-list">{activity.map(event => (
              <li key={event.id}>
                <span className="row-copy"><strong>{event.title}</strong></span>
                <time dateTime={event.date}>{event.time}</time>
              </li>
            ))}</ol>
            <WorkspaceLink className="text-link" href="/lecturer/notifications">Notification history <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>
          </section>
          <section aria-label="Shortcuts">
            <div className="quick-actions">{quickActions.map(action => (
              <WorkspaceLink key={action.href} href={action.href}>
                <action.icon size={16} aria-hidden="true" /><span>{action.phase ? `${action.label} preview` : action.label}</span><ArrowUpRight size={14} aria-hidden="true" />
              </WorkspaceLink>
            ))}</div>
          </section>
        </div>
      </details>

    </div>
  )
}
