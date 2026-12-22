import { useResource } from '../lecturer/courseApi'
import { Pill } from '../lecturer/ui'
import { levelLabels, levelTone, percent, studentProgressEndpoint, type StudentProgressView } from './analyticsApi'
import './analytics.css'

/** Module 2 embed: the signed-in student's own estimates. The server derives the student from the session. */
export function StudentProgress({ courseId, asOf }: { courseId: string; asOf?: string }) {
  const progress = useResource<StudentProgressView>(studentProgressEndpoint(courseId, asOf))
  if (progress.state === 'loading') return <p role="status">Loading your progress…</p>
  if (progress.state === 'error') return <p className="course-error" role="alert">{progress.message}</p>
  const data = progress.data
  return <section className="student-progress" aria-labelledby="student-progress-title">
    <h2 id="student-progress-title">My progress</h2>
    <p className="analytics-hint">{data.notice}</p>
    {data.data_provenance.includes('synthetic') && <p><Pill tone="watch">Synthetic demo data</Pill></p>}
    <ul className="mastery-bars" aria-label="My estimated mastery by concept">
      {data.concepts.map(item => <li key={item.id}>
        <span className="mastery-name">{item.name}</span>
        <span className="mastery-track" aria-hidden="true">
          {item.mastery !== null && <span className={'mastery-fill level-' + item.level} style={{ width: Math.max(2, item.mastery * 100) + '%' }} />}
        </span>
        <span className="mastery-value">{item.mastery !== null ? percent(item.mastery) : ''} <Pill tone={levelTone[item.level]}>{levelLabels[item.level]}</Pill></span>
      </li>)}
    </ul>
    {!!data.suggestions.length && <><h3>Practice suggestions</h3><ul>{data.suggestions.map(text => <li key={text}>{text}</li>)}</ul></>}
  </section>
}
