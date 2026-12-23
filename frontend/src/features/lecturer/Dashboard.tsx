import { useState, type ReactNode } from 'react'
import { ArrowRight, ArrowUpRight } from 'lucide-react'
import { WorkspaceLink } from './routes'
import { agentFor } from './agentApi'
import { coursePath, coursesPath } from './CourseForms'
import { useResource, type Course, type CourseDetail } from './courseApi'
import { recommendationEndpoint, recommendationsFor, priorityLabels, type RecommendationDirectory } from './recommendationApi'
import { materialsFor, type Material } from './materialApi'
import { DashboardMissions } from './Missions'
import { studentsFor, type Enrollment } from './enrollmentApi'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import './decision-desk.css'

function OverviewCourse({ course, revision, switcher }: { course: Course; revision: number; switcher: ReactNode }) {
  const [attempt, setAttempt] = useState(0)
  const version = revision + attempt
  const query = new URLSearchParams({ course_id: course.id })
  const detail = useResource<CourseDetail>('/courses/' + course.id, version)
  const roster = useResource<Enrollment[]>('/enrollments?' + query + '&status=active', version)
  const materials = useResource<Material[]>('/materials?' + query, version)
  const recommendations = useResource<RecommendationDirectory>(recommendationEndpoint(course.id), version)
  const archived = course.status === 'archived'
  const pending = recommendations.state === 'ready'
    ? recommendations.data.recommendations.filter(item => item.current && item.status === 'pending') : []
  const [lead, ...others] = pending
  const metrics = [
    { label: 'Weekly topics', href: coursePath(course.id) + '?view=topics',
      value: detail.state === 'ready' ? detail.data.topics.filter(item => !item.archived_at).length : null },
    { label: 'Learning objectives', href: coursePath(course.id) + '?view=objectives',
      value: detail.state === 'ready' ? detail.data.objectives.filter(item => !item.archived_at).length : null },
    { label: 'Learning materials', href: materialsFor(course.id),
      value: materials.state === 'ready' ? materials.data.length : null },
    { label: 'Active enrollments', href: studentsFor(course.id),
      value: roster.state === 'ready' ? roster.data.length : null },
  ]
  const metricsPending = [detail, roster, materials].some(resource => resource.state === 'loading')
  const metricsError = [detail, roster, materials].some(resource => resource.state === 'error')
  const retry = () => setAttempt(value => value + 1)
  const briefing = archived ? 'This archived course is available for reference.'
    : recommendations.state === 'loading' ? 'Checking course records…'
    : recommendations.state === 'error' ? 'Recommendations are temporarily unavailable.'
    : lead ? pending.length + (pending.length === 1 ? ' recommendation needs' : ' recommendations need') + ' review. '
        + (lead.priority === 'high' ? 'Start with the high-priority item below.' : 'The next action is highlighted below.')
    : 'No recommendations need review for this course.'

  return <>
    <PageHead title="Teaching Decision Desk" detail={<>{switcher}<span>{course.semester} · {course.academic_year}</span>{archived && <span>Archived</span>}</>}
      actions={<WorkspaceLink className="button secondary-button" href={coursePath(course.id)}>Course plan <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>} />

    <Sheet className="sheet-tiles" id="overview-briefing" title="Agent briefing" note={briefing}
      actions={<WorkspaceLink className="button primary-button" href={agentFor(course.id)}>Open Lecturer Agent <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>}>
      <section aria-label="Course overview metrics" aria-busy={metricsPending}>
        <dl className="tiles overview-metrics">{metrics.map(metric => <div className="tile" key={metric.label}>
          <dt><WorkspaceLink className="tile-label" href={metric.href}>{metric.label} <ArrowUpRight size={17} aria-hidden="true" /></WorkspaceLink></dt>
          <dd className="tile-value">{metric.value ?? <><span aria-hidden="true">—</span><span className="sr-only">Unavailable</span></>}</dd>
        </div>)}</dl>
        {metricsError && <p className="overview-resource-note" role="alert">Some course counts are unavailable. <button type="button" className="plain-button" onClick={retry}>Try again</button></p>}
      </section>
    </Sheet>

    <Sheet id="overview-recommendations" title="Teaching priorities" note="What to do next in this course, based on its own records."
      actions={<WorkspaceLink className="text-link" href={recommendationsFor(course.id)}>View all recommendations <ArrowRight size={15} aria-hidden="true" /></WorkspaceLink>}>
        {recommendations.state === 'loading' && <p className="overview-resource-note" role="status">Loading recommendations…</p>}
        {recommendations.state === 'error' && <p className="course-error" role="alert">{recommendations.message} <button type="button" className="plain-button" onClick={retry}>Try again</button></p>}
        {recommendations.state === 'ready' && !lead && <p className="overview-resource-note">{archived ? 'Open recommendations to see saved reviews.' : 'Your recommendation queue is clear.'}</p>}
        {lead && <>
          <div className="overview-primary">
            <span className={'decision-priority priority-' + lead.priority}>{priorityLabels[lead.priority]}</span>
            <h3 dir="auto">{lead.title}</h3>
            <p>{lead.action}</p>
            <WorkspaceLink className="button secondary-button" href={recommendationsFor(course.id, lead.id)}>Review in recommendations <ArrowRight size={15} aria-hidden="true" /></WorkspaceLink>
          </div>
          {!!others.length && <ul className="overview-additional" aria-label="More recommendations">
            {others.slice(0, 3).map(item => <li key={item.id}><WorkspaceLink href={recommendationsFor(course.id, item.id)}>
              <bdi>{item.title}</bdi><ArrowRight size={15} aria-hidden="true" />
            </WorkspaceLink></li>)}
          </ul>}
        </>}
    </Sheet>
    <DashboardMissions course={course} />
  </>
}

export function Dashboard({ course, revision, loading, error, retry, switcher }: {
  course?: Course; revision: number; loading: boolean; error: string; retry: () => void; switcher: ReactNode
}) {
  if (course) return <OverviewCourse key={course.id} course={course} revision={revision} switcher={switcher} />
  return <>
    <PageHead title="Teaching Decision Desk" detail={switcher} />
    <Sheet title="Select a course" note="Use the course switcher or create a course to see its overview."
      actions={!loading && !error && <WorkspaceLink className="button primary-button" href={coursesPath + '/new'}>Create a course <ArrowUpRight size={15} aria-hidden="true" /></WorkspaceLink>}>
      {loading ? <p role="status">Loading your courses…</p> : error
        ? <p className="course-error" role="alert">{error} <button className="plain-button" type="button" onClick={retry}>Try again</button></p>
        : <p>No course is selected.</p>}
    </Sheet>
  </>
}
