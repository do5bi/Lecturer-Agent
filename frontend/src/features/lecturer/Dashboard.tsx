import { useId, useState } from 'react'
import { ArrowUpRight, ChevronDown, ChevronRight, ClipboardList, FileText, Network, Sparkles } from 'lucide-react'
import { activity, concepts, demoSnapshot, missions, students, type Student } from './demo'
import { quickActions, updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Dialog, Meter, Pill } from './ui'
import { coursePath, coursesPath } from './CourseForms'
import { planCount, type Course, type CourseDetail } from './courseApi'
import { TeachingDesk } from './TeachingDesk'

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
      <ProgressRows key={view} view={view} />
    </section>
  )
}

function ProgressRows({ view }: { view: 'concepts' | 'students' }) {
  const [selected, setSelected] = useState<string | null>(null)
  const detailId = useId()
  const data = view === 'concepts'
    ? orderedConcepts.map(concept => ({ label: concept.name, value: concept.value, tone: concept.tone, signal: conceptSignals[concept.tone], detail: concept.detail }))
    : students.map(student => ({ label: student.name, value: student.progress, tone: student.tone, signal: student.state, detail: student.next }))

  return <>
    <p className="progress-lead">{view === 'concepts' ? 'Reinforce subnet masks first.' : 'Start with learners who need support.'}</p>
    <p className="progress-note">Fictional practice estimates</p>
    <ul className="chart" aria-label={view === 'concepts' ? 'Estimated concept mastery' : 'Estimated student progress'}>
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


function Support({ onStudent }: { onStudent: (student: Student) => void }) {
  return (
    <section className="section-panel" id="student-support" aria-labelledby="support-title">
      <div className="section-heading">
        <h2 id="support-title">Student support</h2>
        <WorkspaceLink className="text-link" href="/lecturer/students">Students preview <ArrowUpRight size={15} /></WorkspaceLink>
      </div>
      <ul className="support-list">
        {students.map(student => <li key={student.id}>
          <button type="button" className="student-row" onClick={() => onStudent(student)} aria-label={`Review support for ${student.name}, ${student.state}`}>
            <span className="row-copy"><strong>{student.name}</strong><span>{student.concept}</span></span>
            <span className="student-state">{student.state}</span>
            <ChevronRight className="row-arrow" size={15} />
          </button>
        </li>)}
      </ul>
    </section>
  )
}

function Missions() {
  return (
    <section className="section-panel" id="learning-missions" aria-labelledby="missions-title">
      <div className="section-heading">
        <h2 id="missions-title">Learning missions</h2>
        <WorkspaceLink className="text-link" href="/lecturer/missions">Missions preview <ArrowUpRight size={15} /></WorkspaceLink>
      </div>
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
    <div className="panel course-panel course-summary"><h2>Learning signals</h2><p>Learning analytics, mission activity, and AI recommendations are planned for later integrations.</p></div>
  </section>
  return <DemoDashboard course={course} />
}

function DemoDashboard({ course }: { course: Course }) {
  const [student, setStudent] = useState<Student | null>(null)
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
          <Support onStudent={setStudent} />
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
      {student && <Dialog title={student.name} onClose={() => setStudent(null)}>
        <p className="dialog-description">Fictional student · Demonstration estimate</p>
        <Pill tone={student.tone}>{student.state}</Pill>
        <dl className="details-list">
          <div><dt>Current concept</dt><dd>{student.concept}</dd></div>
          <div><dt>Estimated progress</dt><dd>{student.progress}%</dd></div>
          <div><dt>Suggested support</dt><dd>{student.next}</dd></div>
        </dl>
      </Dialog>}
    </div>
  )
}
