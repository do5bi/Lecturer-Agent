import { useId, useState } from 'react'
import { ArrowDown, ArrowDownRight, ArrowRight, ArrowUpRight, CalendarDays, ChevronDown, ChevronRight, CircleHelp, ClipboardList, FileText, Network, Sparkles, Target, Users, WandSparkles } from 'lucide-react'
import { activity, concepts, demoSnapshot, evidence, missions, recommendations, students, type Student } from './demo'
import { quickActions, WorkspaceLink } from './routes'
import { Dialog, Meter, Pill } from './ui'
import { coursePath, coursesPath } from './CourseForms'
import { planCount, type Course, type CourseDetail } from './courseApi'

const activeMissions = missions.filter(mission => mission.active)
const completedAssignments = activeMissions.reduce((sum, mission) => sum + mission.done, 0)
const totalAssignments = activeMissions.length * students.length
const completion = Math.round(100 * completedAssignments / totalAssignments)
const stats = [
  { icon: Users, label: 'Enrolled students', value: students.length, note: '2 may need support', href: '#student-support' },
  { icon: ClipboardList, label: 'Active missions', value: activeMissions.length, note: 'Next deadline 30 Nov', href: '#learning-missions' },
  { icon: Target, label: 'Mission completion', value: `${completion}%`, note: `${completedAssignments} of ${totalAssignments} active assignments`, href: '#learning-missions' },
  { icon: WandSparkles, label: 'Pending recommendations', value: recommendations.length, note: '1 priority intervention', href: '#agent-briefing' },
]

export const activityIcons = { agent: Sparkles, mission: ClipboardList, material: FileText }

const conceptSignals = { good: 'Strength', watch: 'Developing', urgent: 'Priority gap' }

function ProgressPanel() {
  const [view, setView] = useState<'concepts' | 'students'>('concepts')
  const [selected, setSelected] = useState<string | null>(null)
  const detailId = useId()
  const data = view === 'concepts'
    ? concepts.map(concept => ({ label: concept.name, value: concept.value, tone: concept.tone, signal: conceptSignals[concept.tone], detail: concept.detail }))
    : students.map(student => ({ label: student.name, value: student.progress, tone: student.tone, signal: student.state, detail: student.next }))
  const selection = data.find(item => item.label === selected)

  function changeView(next: 'concepts' | 'students') {
    setView(next)
    setSelected(null)
  }

  return (
    <section className="progress-panel panel" aria-labelledby="progress-title">
      <div className="section-kicker"><Target size={15} /> Learning signal</div>
      <div className="progress-heading">
        <h2 id="progress-title">Learning progress</h2>
        <div className="segmented" role="group" aria-label="Progress view">
          <button type="button" aria-pressed={view === 'concepts'} onClick={() => changeView('concepts')}>Concepts</button>
          <button type="button" aria-pressed={view === 'students'} onClick={() => changeView('students')}>Students</button>
        </div>
      </div>
      <ul className="chart" aria-label={view === 'concepts' ? 'Estimated topic mastery' : 'Estimated student progress'}>
        {data.map(item => (
          <li key={item.label}>
            <button className="chart-row" type="button" aria-label={`${item.label}, ${item.value}%`} aria-expanded={selected === item.label}
              aria-controls={selected === item.label ? detailId : undefined}
              onClick={() => setSelected(selected === item.label ? null : item.label)}>
              <span className="chart-label">
                <span>{item.label}</span>
                <span className="chart-value"><strong>{item.value}%</strong><ChevronDown size={15} /></span>
              </span>
              <Meter label={item.label} value={item.value} tone={item.tone} />
            </button>
          </li>
        ))}
      </ul>
      <div className="chart-insight" aria-live="polite">
        {selection
          ? <div id={detailId}><Pill tone={selection.tone}>{selection.signal}</Pill><p>{selection.detail}</p></div>
          : <div className="chart-guide"><CircleHelp size={15} /><p>Select a bar for context. These demo estimates are not grades.</p></div>}
      </div>
    </section>
  )
}

function Briefing({ onEvidence }: { onEvidence: () => void }) {
  return (
    <section className="briefing" id="agent-briefing" aria-labelledby="briefing-title">
      <div className="network-mark" aria-hidden="true"><Network strokeWidth={0.6} /></div>
      <div className="briefing-meta">
        <span><span className="agent-icon"><Sparkles size={19} /></span> Central Lecturer Agent</span>
        <span className="briefing-demo"><span /> Demo mode</span>
      </div>
      <div className="briefing-copy">
        <p className="briefing-label">Latest learning observation</p>
        <h2 id="briefing-title">Subnet masks need another pass.</h2>
        <p>Network and broadcast addresses are strengths in this sample. Two of three fictional learners still confuse where the network ends and the host bits begin.</p>
      </div>
      <div className="briefing-next">
        <ArrowDownRight size={19} />
        <div><strong>Recommended teaching action</strong><p>{recommendations[0].action}</p></div>
      </div>
      <div className="briefing-actions">
        <button type="button" className="button briefing-button" onClick={onEvidence}>Review recommendation <ArrowRight size={16} /></button>
        <WorkspaceLink className="briefing-link" href="/lecturer/agent" aria-label="Open Agent Workspace"><span><span className="briefing-link-verb">Open </span>Agent Workspace</span><ArrowUpRight size={15} /></WorkspaceLink>
        <span className="reference-count">{evidence.length} demo references</span>
      </div>
    </section>
  )
}

function Support({ onStudent }: { onStudent: (student: Student) => void }) {
  return (
    <section className="panel section-panel" id="student-support" aria-labelledby="support-title">
      <div className="section-heading">
        <div><div className="section-kicker"><Users size={15} /> Individual learning</div><h2 id="support-title">Student support</h2></div>
        <WorkspaceLink className="text-link" href="/lecturer/students">All students <ArrowUpRight size={15} /></WorkspaceLink>
      </div>
      <ul className="support-list">
        {students.map(student => <li key={student.id}>
          <button type="button" className="student-row" onClick={() => onStudent(student)} aria-label={`Review support for ${student.name}`}>
            <span className={`student-avatar tone-${student.tone}`}>{student.initials}</span>
            <span className="row-copy"><strong>{student.name}</strong><span>{student.concept}</span></span>
            <Pill tone={student.tone}>{student.state}</Pill>
            <ChevronRight className="row-arrow" size={15} />
          </button>
        </li>)}
      </ul>
    </section>
  )
}

function Missions() {
  return (
    <section className="panel section-panel" id="learning-missions" aria-labelledby="missions-title">
      <div className="section-heading">
        <div><div className="section-kicker"><ClipboardList size={15} /> Assignments</div><h2 id="missions-title">Learning missions</h2></div>
        <WorkspaceLink className="text-link" href="/lecturer/missions">All missions <ArrowUpRight size={15} /></WorkspaceLink>
      </div>
      <ul className="mission-list">
        {missions.map(mission => <li key={mission.title} className="mission-row">
          <span className="row-copy"><strong>{mission.title}</strong><span>{mission.topic} · <time dateTime={mission.date}>{mission.active ? 'Due ' : 'Closed '}{mission.deadline}</time></span></span>
          <div className="mission-meter">
            <span>{mission.done}/{students.length} complete</span>
            <Meter value={mission.done} max={students.length} label={`${mission.title} completion`} tone={mission.active ? 'watch' : 'good'} />
          </div>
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
  return <DemoDashboard course={course} term={term} />
}

function DemoDashboard({ course, term }: { course: Course; term: string }) {
  const [showEvidence, setShowEvidence] = useState(false)
  const [student, setStudent] = useState<Student | null>(null)
  return (
    <>
      <header className="page-intro">
        <div>
          <p className="course-context"><Network size={15} /> {course.code} <span aria-hidden="true">/</span> {course.name}</p>
          <h1 id="workspace-title" tabIndex={-1}>Teaching overview</h1>
          <p className="page-summary">{term} <span className="data-source">Demo snapshot · Week {demoSnapshot.week} · {demoSnapshot.topic}</span></p>
        </div>
        <div className="intro-actions">
          <span className="date"><CalendarDays size={16} /> <time dateTime={demoSnapshot.date}>{demoSnapshot.dateLabel}</time></span>
          <WorkspaceLink className="button primary-button" href="/lecturer/missions/new">Create a mission <ArrowUpRight size={15} /></WorkspaceLink>
        </div>
      </header>
      <dl className="stats-strip" aria-label="Course overview">
        {stats.map(stat => <div className="stat" key={stat.label}>
          <dt><stat.icon size={16} /> {stat.label}</dt>
          <dd><strong>{stat.value}</strong><a href={stat.href}>{stat.note}<ArrowDown size={12} /></a></dd>
        </div>)}
      </dl>
      <div className="dashboard-pair dashboard-primary">
        <Briefing onEvidence={() => setShowEvidence(true)} />
        <ProgressPanel />
      </div>
      <div className="dashboard-pair dashboard-secondary">
        <Support onStudent={setStudent} />
        <Missions />
      </div>
      <div className="dashboard-pair dashboard-secondary">
        <section className="panel section-panel" aria-labelledby="activity-title">
          <div className="section-heading"><h2 id="activity-title">Recent activity</h2><WorkspaceLink className="text-link" href="/lecturer/notifications">Notifications <ArrowUpRight size={15} /></WorkspaceLink></div>
          <ol className="activity-list">{activity.map(event => {
            const Icon = activityIcons[event.kind]
            return <li key={event.id}>
              <span className="activity-icon"><Icon size={16} /></span>
              <span className="row-copy"><strong>{event.title}</strong><span>{event.detail}</span></span>
              <time dateTime={event.date}>{event.time}</time>
            </li>
          })}</ol>
        </section>
        <section className="panel section-panel" aria-labelledby="actions-title">
          <div className="section-heading"><h2 id="actions-title">Quick actions</h2></div>
          <div className="quick-actions">{quickActions.map(action =>
            <WorkspaceLink key={action.href} href={action.href}><action.icon size={17} /><span>{action.label}</span><ArrowUpRight size={14} /></WorkspaceLink>
          )}</div>
        </section>
      </div>
      {showEvidence && <Dialog title="Review recommendation" onClose={() => setShowEvidence(false)}>
        <p className="dialog-description">Mock recommendation based on fictional exercises. The two evidence references are shown below.</p>
        <ol className="evidence-list">{evidence.map(item => <li key={item.title}><strong>{item.title}</strong><p>{item.detail}</p></li>)}</ol>
        <h3 className="dialog-subtitle">Suggested interventions</h3>
        <ul className="evidence-list">{recommendations.map(item => <li key={item.title}><strong>{item.title}</strong><p>{item.action}</p></li>)}</ul>
        <WorkspaceLink className="button primary-button" href="/lecturer/recommendations" onClick={() => setShowEvidence(false)}>AI Recommendations <ArrowRight size={15} /></WorkspaceLink>
      </Dialog>}
      {student && <Dialog title={student.name} onClose={() => setStudent(null)}>
        <p className="dialog-description">Fictional student · Demonstration estimate</p>
        <Pill tone={student.tone}>{student.state}</Pill>
        <dl className="details-list">
          <div><dt>Current concept</dt><dd>{student.concept}</dd></div>
          <div><dt>Estimated progress</dt><dd>{student.progress}%</dd></div>
          <div><dt>Suggested support</dt><dd>{student.next}</dd></div>
        </dl>
      </Dialog>}
    </>
  )
}
