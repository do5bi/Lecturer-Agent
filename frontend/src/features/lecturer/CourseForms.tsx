import { cloneElement, useId, useState, type FormEvent, type ReactElement } from 'react'
import { Check } from 'lucide-react'
import { ApiError, errorMessage } from '../../app/api'
import { courseMutation, semesters, useResource, type Course, type CourseDetail, type CourseInput, type CourseTopic, type LearningObjective, type ObjectiveInput, type Semester, type TopicInput } from './courseApi'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import { WorkspaceLink } from './routes'
import { Dialog, Pill } from './ui'

export const coursesPath = '/lecturer/courses'

export function coursePath(id: string) {
  return `${coursesPath}/${id}`
}

type Issues = Record<string, string>

export function Field({ label, issue, children, hint, wide }: {
  label: string
  issue?: string
  children: ReactElement<{ id?: string; 'aria-describedby'?: string }>
  hint?: string
  wide?: boolean
}) {
  const id = useId()
  const noteId = id + '-note'
  return <div className={`course-field${wide ? ' field-wide' : ''}`}>
    <label htmlFor={id}>{label}</label>
    {cloneElement(children, { id, 'aria-describedby': issue || hint ? noteId : undefined })}
    {issue ? <small id={noteId} className="field-error">{issue}</small> : hint && <small id={noteId}>{hint}</small>}
  </div>
}

export function useSubmission() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [issues, setIssues] = useState<Issues>({})

  async function run(save: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError('')
    setIssues({})
    try {
      await save()
    } catch (failure) {
      setError(errorMessage(failure))
      if (failure instanceof ApiError) setIssues(failure.fields)
    } finally {
      setBusy(false)
    }
  }

  function editField(event: FormEvent<HTMLFormElement>) {
    const field = (event.target as HTMLInputElement).name
    if (!Object.hasOwn(issues, field)) return
    const next = { ...issues }
    delete next[field]
    setIssues(next)
    if (!Object.keys(next).length) setError('')
  }

  return { busy, error, issues, run, editField }
}

function readCourseForm(form: HTMLFormElement): CourseInput {
  const fields = new FormData(form)
  return {
    name: String(fields.get('name') ?? ''), code: String(fields.get('code') ?? ''),
    description: String(fields.get('description') ?? ''),
    semester: String(fields.get('semester') ?? '') as Semester, academic_year: String(fields.get('academic_year') ?? ''),
  }
}

const courseDraftKey = (userId: string) => 'lecturer-agent-course-draft:' + userId

export function clearCourseDraft(userId: string) {
  try { sessionStorage.removeItem(courseDraftKey(userId)) } catch { /* Storage may be unavailable. */ }
}

function readDraft(userId: string): Partial<CourseInput> {
  try {
    const value: Partial<CourseInput> = JSON.parse(sessionStorage.getItem(courseDraftKey(userId)) ?? '{}')
    return {
      name: typeof value?.name === 'string' ? value.name : undefined,
      code: typeof value?.code === 'string' ? value.code : undefined,
      description: typeof value?.description === 'string' ? value.description : undefined,
      academic_year: typeof value?.academic_year === 'string' ? value.academic_year : undefined,
      semester: semesters.find(option => option === value?.semester),
    }
  } catch { return {} }
}

function CourseForm({ course, userId, csrf, onSaved }: { course?: Course, userId: string, csrf: string, onSaved: (course: Course) => void }) {
  const { busy, error, issues, run, editField } = useSubmission()
  const [initial] = useState(() => course ?? readDraft(userId))

  function change(event: FormEvent<HTMLFormElement>) {
    editField(event)
    if (course) return
    try {
      sessionStorage.setItem(courseDraftKey(userId), JSON.stringify(readCourseForm(event.currentTarget)))
    } catch { /* Keep the current form usable if storage is unavailable. */ }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const input = readCourseForm(event.currentTarget)
    void run(async () => {
      const saved = await courseMutation(course ? '/' + course.id : '', csrf, course ? 'PUT' : 'POST', input)
      if (!course) clearCourseDraft(userId)
      onSaved(saved)
    })
  }

  return <form className="course-form" onSubmit={submit} onChange={change}>
    <div className="course-form-grid">
      <Field label="Course name" issue={issues.name} wide>
        <input name="name" defaultValue={initial.name} minLength={2} maxLength={160} required aria-invalid={!!issues.name} />
      </Field>
      <Field label="Course code" issue={issues.code} hint="Use 2–24 letters, digits, or hyphens.">
        <input name="code" defaultValue={initial.code} placeholder="NET302" minLength={2} maxLength={24} pattern="[A-Za-z0-9][A-Za-z0-9\-]{1,23}" required aria-invalid={!!issues.code} />
      </Field>
      <Field label="Academic year" issue={issues.academic_year} hint="Enter consecutive years as YYYY/YYYY.">
        <input name="academic_year" defaultValue={initial.academic_year} placeholder="2026/2027" maxLength={9} pattern="[0-9]{4}/[0-9]{4}" required aria-invalid={!!issues.academic_year} />
      </Field>
      <Field label="Semester" issue={issues.semester}>
        <select name="semester" defaultValue={initial.semester ?? semesters[0]} aria-invalid={!!issues.semester}>
          {semesters.map(semester => <option key={semester}>{semester}</option>)}
        </select>
      </Field>
      <Field label="Description" issue={issues.description} wide>
        <textarea name="description" defaultValue={initial.description} rows={4} maxLength={4000} aria-invalid={!!issues.description} />
      </Field>
    </div>
    {error && <p className="course-error" role="alert">{error}</p>}
    <div className="form-actions">
      <button className="button primary-button" disabled={busy}><Check size={16} />{busy ? 'Saving…' : course ? 'Save changes' : 'Create course'}</button>
      <WorkspaceLink className="button secondary-button" href={course ? coursePath(course.id) : coursesPath} onClick={event => {
        if (busy) event.preventDefault()
        else if (!course) clearCourseDraft(userId)
      }}>Cancel</WorkspaceLink>
    </div>
  </form>
}

/** The line under the name of an opened course. It stays the same on every page of that course. */
export function CourseFacts({ course }: { course: Pick<Course, 'code' | 'semester' | 'academic_year' | 'status'> }) {
  return <><strong>{course.code}</strong><span>{course.semester} · {course.academic_year}</span>
    <Pill tone={course.status === 'active' ? 'good' : 'neutral'}>{course.status === 'active' ? 'Active' : 'Archived'}</Pill></>
}

export function CourseFormPage({ courseId, known, userId, csrf, onSaved }: {
  courseId?: string
  known?: Course
  userId: string
  csrf: string
  onSaved: (course: Course) => void
}) {
  const resource = useResource<CourseDetail>(courseId ? '/courses/' + courseId : null)
  const course = resource.state === 'ready' ? resource.data : undefined
  const shown = course ?? known
  return <>
    <PageHead title={courseId ? shown?.name ?? 'Course details' : 'Create a course'}
      detail={courseId ? shown && <CourseFacts course={shown} /> : 'Set up a course offering for one semester.'} />
    <Sheet title={courseId ? 'Edit course' : 'Course details'}
      note={courseId ? 'Update the course information for this offering.' : 'You can add weekly topics and objectives after saving.'}>
      {courseId && resource.state === 'loading' ? <p role="status">Loading course…</p>
        : courseId && resource.state === 'error' ? <p className="course-error" role="alert">{resource.message}</p>
        : course?.status === 'archived' ? <p className="course-notice">Restore this course before editing it.</p>
        : <CourseForm key={course?.id ?? 'new'} course={course} userId={userId} csrf={csrf} onSaved={onSaved} />}
    </Sheet>
  </>
}

export type ItemEditor = { type: 'topic'; item?: CourseTopic } | { type: 'objective'; item?: LearningObjective }

export function CourseItemEditor({ editor, courseId, csrf, close, onSaved }: {
  editor: ItemEditor
  courseId: string
  csrf: string
  close: () => void
  onSaved: (message: string) => void
}) {
  const { busy, error, issues, run, editField } = useSubmission()
  const title = `${editor.item ? 'Edit' : 'Add'} ${editor.type === 'topic' ? 'weekly topic' : 'learning objective'}`

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    void run(async () => {
      const path = '/' + courseId + (editor.type === 'topic' ? '/topics' : '/objectives') + (editor.item ? '/' + editor.item.id : '')
      const input: TopicInput | ObjectiveInput = editor.type === 'topic'
        ? { title: String(form.get('title')), week: Number(form.get('week')), content: String(form.get('content')) }
        : { text: String(form.get('text')) }
      await courseMutation(path, csrf, editor.item ? 'PUT' : 'POST', input)
      onSaved(`${editor.type === 'topic' ? 'Topic' : 'Learning objective'} saved.`)
    })
  }

  return <Dialog title={title} onClose={() => { if (!busy) close() }}>
    <form className="course-form" onSubmit={submit} onChange={editField}>
      {editor.type === 'topic' ? <>
        <Field label="Topic title" issue={issues.title}>
          <input data-initial-focus name="title" defaultValue={editor.item?.title} required minLength={2} maxLength={160} aria-invalid={!!issues.title} />
        </Field>
        <Field label="Week number" issue={issues.week}>
          <input name="week" type="number" min={1} max={53} step={1} defaultValue={editor.item?.week ?? 1} required aria-invalid={!!issues.week} />
        </Field>
        <Field label="Weekly content" issue={issues.content}>
          <textarea name="content" defaultValue={editor.item?.content} maxLength={6000} rows={4} aria-invalid={!!issues.content} />
        </Field>
      </> : <Field label="Learning objective" issue={issues.text}>
        <textarea data-initial-focus name="text" defaultValue={editor.item?.text} required minLength={3} maxLength={1000} rows={4} aria-invalid={!!issues.text} />
      </Field>}
      {error && <p className="course-error" role="alert">{error}</p>}
      <div className="form-actions">
        <button className="button primary-button" disabled={busy}>{busy ? 'Saving…' : editor.type === 'topic' ? 'Save topic' : 'Save objective'}</button>
        <button className="button secondary-button" disabled={busy} type="button" onClick={close}>Cancel</button>
      </div>
    </form>
  </Dialog>
}

export function ConfirmCourseAction({ title, description, label, operation, close }: {
  title: string
  description: string
  label: string
  operation: () => Promise<void>
  close: () => void
}) {
  const { busy, error, run } = useSubmission()
  return <Dialog title={title} onClose={() => { if (!busy) close() }}>
    <p className="dialog-description">{description}</p>
    {error && <p className="course-error" role="alert">{error}</p>}
    <div className="form-actions">
      <button type="button" className="button secondary-button" data-initial-focus disabled={busy} onClick={close}>Cancel</button>
      <button type="button" className="button primary-button" disabled={busy} onClick={() => void run(operation)}>{busy ? 'Saving…' : label}</button>
    </div>
  </Dialog>
}
