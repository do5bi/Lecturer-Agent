import { useState, type FormEvent } from 'react'
import { Check } from 'lucide-react'
import { Field, useSubmission } from './CourseForms'
import { useResource, type Course, type CourseDetail } from './courseApi'
import { fileSize, materialsFor, materialsPath, materialTypes, saveMaterial, type Material } from './materialApi'
import { useWorkspaceQuery, WorkspaceLink } from './routes'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'

function MaterialForm({ material, courses, csrf, onSaved }: {
  material?: Material
  courses: Course[]
  csrf: string
  onSaved: (material: Material, message: string) => void
}) {
  const params = useWorkspaceQuery()
  const preferredCourse = courses.find(course => course.id === params.get('course_id') && course.status === 'active')
  const [courseId, setCourseId] = useState(material?.course_id ?? preferredCourse?.id ?? '')
  const [topicId, setTopicId] = useState(material?.topic_id ?? (preferredCourse ? params.get('topic_id') ?? '' : ''))
  const [fileIssue, setFileIssue] = useState('')
  const [studentVisible, setStudentVisible] = useState(material?.student_visible ?? false)
  const [agentUse, setAgentUse] = useState(material?.agent_use ?? false)
  const { busy, error, issues, run, editField } = useSubmission()
  const topics = useResource<CourseDetail>(courseId ? '/courses/' + courseId : null)
  const limits = useResource<{ max_upload_bytes: number }>('/materials/limits')
  const available = topics.state === 'ready' ? topics.data.topics.filter(topic => !topic.archived_at || topic.id === material?.topic_id) : []
  const validTopicId = available.some(topic => topic.id === topicId) ? topicId : ''
  const maxBytes = limits.state === 'ready' ? limits.data.max_upload_bytes : null
  const activeCourses = courses.filter(course => course.status === 'active')
  const currentCourse = courses.find(course => course.id === courseId)
  const blocked = !courseId || currentCourse?.status !== 'active' || topics.state !== 'ready'

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (blocked || fileIssue) return
    const form = new FormData(event.currentTarget)
    const file = form.get('file')
    if (file instanceof File && !file.name) form.delete('file')
    form.set('topic_id', validTopicId)
    form.set('student_visible', String(studentVisible))
    form.set('agent_use', String(studentVisible && agentUse))
    void run(async () => {
      const saved = await saveMaterial(csrf, form, material?.id)
      onSaved(saved, material ? 'Material updated.' : 'Material uploaded.')
    })
  }

  return <form className="material-form course-form" onSubmit={submit} onChange={editField}>
    <div className="course-form-grid">
      <Field label="Material title" issue={issues.title} wide>
        <input name="title" required maxLength={160} defaultValue={material?.title} aria-invalid={!!issues.title} />
      </Field>
      <Field label="Course" issue={issues.course_id}>
        <select name="course_id" required value={courseId} aria-invalid={!!issues.course_id} onChange={event => {
          setCourseId(event.target.value)
          setTopicId('')
          setStudentVisible(false)
          setAgentUse(false)
        }}>
          <option value="">Choose a course</option>
          {currentCourse?.status === 'archived' && <option value={currentCourse.id}>{currentCourse.name} (archived)</option>}
          {activeCourses.map(course => <option key={course.id} value={course.id}>{course.code} · {course.name}</option>)}
        </select>
      </Field>
      <Field label="Weekly topic (optional)" issue={issues.topic_id} hint={courseId && topics.state === 'error' ? topics.message : undefined}>
        <select name="topic_id" disabled={!courseId || topics.state !== 'ready'} value={validTopicId}
          onChange={event => setTopicId(event.target.value)} aria-invalid={!!issues.topic_id}>
          <option value="">{courseId && topics.state === 'loading' ? 'Loading topics…' : 'No weekly topic'}</option>
          {available.map(topic => <option key={topic.id} value={topic.id}>Week {topic.week} · {topic.title}{topic.archived_at ? ' (archived)' : ''}</option>)}
        </select>
      </Field>
      <Field label="Description (optional)" issue={issues.description} wide>
        <textarea name="description" rows={3} maxLength={4000} defaultValue={material?.description} aria-invalid={!!issues.description} />
      </Field>
      <Field label={material ? 'Replacement file (optional)' : 'File'} issue={fileIssue || issues.file} wide
        hint={`PDF, PPT, PPTX, DOC or DOCX${maxBytes ? ` · Up to ${fileSize(maxBytes)}` : ''}`}>
        <input name="file" type="file" required={!material} accept={materialTypes.map(type => '.' + type).join(',')}
          aria-invalid={!!(fileIssue || issues.file)} onChange={event => {
            const file = event.currentTarget.files?.[0]
            if (file && material) { setStudentVisible(false); setAgentUse(false) }
            setFileIssue(file && maxBytes && file.size > maxBytes ? `Choose a file no larger than ${fileSize(maxBytes)}.` : '')
          }} />
      </Field>
    </div>
    <label className="material-visibility">
      <input type="checkbox" checked={studentVisible} onChange={event => {
        setStudentVisible(event.target.checked)
        if (!event.target.checked) setAgentUse(false)
      }} />
      <span>Share with active students in this course</span>
    </label>
    <label className="material-visibility">
      <input type="checkbox" checked={studentVisible && agentUse} disabled={!studentVisible}
        onChange={event => setAgentUse(event.target.checked)} />
      <span>Let the student Personal Agent read and cite this material{studentVisible ? '' : ' (share it with students first)'}</span>
    </label>
    {material && <p className="material-current-file">Current file <strong>{material.original_filename}</strong>. Leave the file field empty to keep it.</p>}
    {currentCourse?.status === 'archived' && <p className="course-notice">Choose an active course to save this material.</p>}
    {!activeCourses.length && <p className="course-notice">Create or restore a course before uploading a file.</p>}
    {error && <p className="course-error" role="alert">{error}</p>}
    <div className="form-actions">
      <button className="button primary-button" disabled={busy || blocked || !!fileIssue}><Check size={16} aria-hidden="true" />{busy ? 'Saving…' : material ? 'Save changes' : 'Upload material'}</button>
      <WorkspaceLink className="button secondary-button" href={courseId ? materialsFor(courseId, validTopicId || undefined) : materialsPath}>Cancel</WorkspaceLink>
    </div>
  </form>
}

export function MaterialEditor({ id, courses, coursesLoading, coursesError, retryCourses, csrf, onSaved }: {
  id?: string
  courses: Course[]
  coursesLoading: boolean
  coursesError: string
  retryCourses: () => void
  csrf: string
  onSaved: (material: Material, message: string) => void
}) {
  const [retry, setRetry] = useState(0)
  const resource = useResource<Material>(id ? '/materials/' + id : null, retry)
  const material = resource.state === 'ready' ? resource.data : undefined
  return <>
    <PageHead title={id ? material?.title ?? 'Edit material' : 'Upload material'}
      detail={id ? material && material.original_filename : 'Add a file to the course materials library.'} />
    <Sheet title={id ? 'Edit material' : 'File and details'} note="You choose who can use the file: the students of the course, and their Personal Agent.">
      {coursesError ? <p className="course-error" role="alert">{coursesError} <button className="plain-button" onClick={retryCourses}>Try again</button></p>
        : coursesLoading || (id && resource.state === 'loading') ? <p role="status">Loading material form…</p>
        : id && resource.state === 'error' ? <p className="course-error" role="alert">{resource.message} <button className="plain-button" onClick={() => setRetry(value => value + 1)}>Try again</button></p>
        : <MaterialForm material={material} courses={courses} csrf={csrf} onSaved={onSaved} />}
    </Sheet>
  </>
}
