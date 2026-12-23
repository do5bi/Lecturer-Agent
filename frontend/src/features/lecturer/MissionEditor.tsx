import { useState, type FormEvent } from 'react'
import { Check } from 'lucide-react'
import { Field, useSubmission } from './CourseForms'
import { useResource, type Course, type CourseDetail } from './courseApi'
import { missionPath, missionsFor, missionsPath, saveMission, type MissionDetail } from './missionApi'
import { useWorkspaceQuery, WorkspaceLink } from './routes'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'

function localTimestamp(iso: string | null | undefined) {
  if (!iso) return ''
  const date = new Date(iso)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export type MissionCourseProps = {
  courses: Course[]
  loading: boolean
  error: string
  retry: () => void
}

function MissionForm({ mission, courses, preferredCourse, csrf, onSaved }: {
  mission?: MissionDetail
  courses: Course[]
  preferredCourse: string
  csrf: string
  onSaved: (mission: MissionDetail) => void
}) {
  const [courseId, setCourseId] = useState(mission?.course_id ?? preferredCourse)
  const [topicId, setTopicId] = useState(mission?.topic_id ?? '')
  const [objectiveIds, setObjectiveIds] = useState(() => mission?.objectives.map(item => item.id) ?? [])
  const [retry, setRetry] = useState(0)
  const [dateIssue, setDateIssue] = useState('')
  const { busy, error, issues, run, editField } = useSubmission()
  const plan = useResource<CourseDetail>(courseId ? '/courses/' + courseId : null, retry)
  const published = mission?.status === 'published'
  const topics = plan.state === 'ready' ? plan.data.topics.filter(item => !item.archived_at || item.id === mission?.topic_id) : []
  const objectives = plan.state === 'ready' ? plan.data.objectives.filter(item => !item.archived_at || mission?.objectives.some(current => current.id === item.id)) : []
  const canSave = !!courseId && plan.state === 'ready' && plan.data.status === 'active'
  const back = mission ? missionPath(mission.id) : preferredCourse ? missionsFor(preferredCourse) : missionsPath
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canSave) return
    const fields = new FormData(event.currentTarget)
    const dueValue = String(fields.get('due_at') ?? '')
    const previousDue = mission?.due_at
    const due = dueValue ? new Date(previousDue && dueValue === localTimestamp(previousDue) ? previousDue : dueValue) : null
    if (due && (!Number.isFinite(due.getTime()) || localTimestamp(due.toISOString()) !== dueValue)) {
      setDateIssue('Choose a valid date and time for your time zone.')
      return
    }
    setDateIssue('')
    void run(async () => onSaved(await saveMission({
      course_id: courseId, topic_id: topicId || null, title: String(fields.get('title')),
      description: String(fields.get('description')), instructions: String(fields.get('instructions')),
      objective_ids: objectiveIds, due_at: due?.toISOString() ?? null,
    }, csrf, mission?.id)))
  }

  return <form className="course-form mission-form" onSubmit={submit} onChange={editField}>
    <div className="course-form-grid">
      <Field label="Mission title" issue={issues.title} wide>
        <input name="title" maxLength={160} required defaultValue={mission?.title} aria-invalid={!!issues.title} />
      </Field>
      <Field label="Course" issue={issues.course_id} hint={published ? 'The course is fixed while this mission is published.' : undefined}>
        <select name="course_id" required value={courseId} disabled={published} aria-invalid={!!issues.course_id}
          onChange={event => { setCourseId(event.target.value); setTopicId(''); setObjectiveIds([]) }}>
          <option value="">Choose a course</option>
          {courses.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
      </Field>
      <Field label="Weekly topic (optional)" issue={issues.topic_id}>
        <select name="topic_id" disabled={!canSave} value={topicId} aria-invalid={!!issues.topic_id}
          onChange={event => setTopicId(event.target.value)}>
          <option value="">No weekly topic</option>
          {topics.map(topic => <option key={topic.id} value={topic.id}>Week {topic.week} · {topic.title}{topic.archived_at ? ' (archived)' : ''}</option>)}
        </select>
      </Field>
      <Field label="Description (optional)" issue={issues.description} wide>
        <textarea name="description" rows={3} maxLength={4000} defaultValue={mission?.description} aria-invalid={!!issues.description} />
      </Field>
      <Field label="Instructions" issue={issues.instructions} hint="Required to publish." wide>
        <textarea name="instructions" rows={5} maxLength={12000} defaultValue={mission?.instructions} required={published} aria-invalid={!!issues.instructions} />
      </Field>
      <Field label="Due date and time" issue={dateIssue || issues.due_at} hint={`Time zone: ${zone}. Required to publish.`}>
        <input name="due_at" type="datetime-local" defaultValue={localTimestamp(mission?.due_at)} required={published}
          aria-invalid={!!(dateIssue || issues.due_at)} onChange={() => setDateIssue('')} />
      </Field>
    </div>
    <fieldset className="mission-objectives" disabled={!canSave}>
      <legend>Learning objectives</legend>
      {objectives.length ? <ul>{objectives.map(item => (
        <li key={item.id}><label><input name="objective_ids" type="checkbox" checked={objectiveIds.includes(item.id)}
          onChange={event => setObjectiveIds(current => event.target.checked ? [...current, item.id] : current.filter(id => id !== item.id))} />
          <span>{item.text}{item.archived_at ? ' (archived)' : ''}</span></label></li>
      ))}</ul> : <p>{courseId ? plan.state === 'loading' ? 'Loading objectives…' : 'No active objectives to select.' : 'Choose a course to see its objectives.'}</p>}
      {issues.objective_ids && <p className="field-error" role="alert">{issues.objective_ids}</p>}
    </fieldset>
    {courseId && plan.state === 'error' && <p className="course-error" role="alert">{plan.message} <button type="button" className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button></p>}
    {error && <p className="course-error" role="alert">{error}</p>}
    <div className="form-actions">
      <button className="button primary-button" disabled={!canSave || busy}><Check size={16} aria-hidden="true" />{busy ? 'Saving…' : published ? 'Save changes' : 'Save draft'}</button>
      <WorkspaceLink className="button secondary-button" href={back}>Cancel</WorkspaceLink>
    </div>
  </form>
}

export function MissionEditor({ id, courses, loading, error, retry, csrf, onSaved }: MissionCourseProps & {
  id?: string; csrf: string; onSaved: (mission: MissionDetail) => void
}) {
  const [revision, setRevision] = useState(0)
  const resource = useResource<MissionDetail>(id ? '/missions/' + id : null, revision)
  const preferred = useWorkspaceQuery().get('course_id')
  const active = courses.filter(item => item.status === 'active')
  const mission = resource.state === 'ready' ? resource.data : undefined
  const locked = mission && (mission.status === 'archived' || mission.course_status === 'archived')
  return <>
    <PageHead title={id ? mission?.title ?? 'Edit mission' : 'Create a mission'}
      detail={id ? mission && mission.course_code + ' · ' + mission.course_name : 'Prepare a learning mission for your review before students see it.'} />
    <Sheet title={id ? 'Edit mission' : 'Mission details'} note={id ? 'Change the instructions, the topic, the objectives or the deadline.' : 'The mission is saved as a draft. You publish it from its own page.'}>
      {loading || (id && resource.state === 'loading') ? <p role="status">Loading mission form…</p>
        : error ? <p className="course-error" role="alert">{error} <button type="button" className="plain-button" onClick={retry}>Try again</button></p>
        : id && resource.state === 'error' ? <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>
        : locked ? <p className="course-notice">Restore {mission.course_status === 'archived' ? 'the course' : 'this mission'} before editing.</p>
        : !active.length ? <p className="course-notice">Create or restore a course before drafting a mission.</p>
        : <MissionForm mission={mission} courses={active} preferredCourse={active.some(item => item.id === preferred) ? preferred! : ''} csrf={csrf} onSaved={onSaved} />}
    </Sheet>
  </>
}
