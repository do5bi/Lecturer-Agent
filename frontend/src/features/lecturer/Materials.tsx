import { useEffect, useRef, useState } from 'react'
import { Download, FileText, Plus, Search } from 'lucide-react'
import { ConfirmCourseAction, Field } from './CourseForms'
import { useResource, type Course, type CourseDetail } from './courseApi'
import { deleteMaterial, fileSize, materialFile, materialsFor, materialsPath, materialTypes, type Material } from './materialApi'
import { updateWorkspaceQuery, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Dialog } from './ui'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import './materials.css'

const date = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

function MaterialRow({ material, onPreview, onRemove }: {
  material: Material
  onPreview: () => void
  onRemove: () => void
}) {
  return <li className="material-row">
    <div className="material-identity">
      <span className="material-kind">{material.file_type.toUpperCase()}</span>
      <div className="material-name">
        <h3>{material.title}</h3><p title={material.original_filename}>{material.original_filename}</p>
      </div>
    </div>
    <div className="material-placement">
      <span>{material.course_code} · {material.course_name}</span>
      <small>{material.topic_title ? `Week ${material.topic_week} · ${material.topic_title}` : 'No weekly topic'}</small>
    </div>
    <div className="material-file-meta">
      <time dateTime={material.uploaded_at}>{date.format(new Date(material.uploaded_at))}</time>
      <small>{fileSize(material.size_bytes)}</small>
    </div>
    <div className="material-actions">
      {material.file_type === 'pdf' && <button className="material-action" type="button" onClick={onPreview} aria-label={`Preview ${material.title}`}>Preview</button>}
      <a className="material-action" href={materialFile(material.id)} download={material.original_filename} aria-label={`Download ${material.title}`}><Download size={15} aria-hidden="true" /> Download</a>
      <WorkspaceLink className="material-action" href={`${materialsPath}/${material.id}/edit`} aria-label={`Edit ${material.title}`}>Edit</WorkspaceLink>
      <button className="material-action material-delete" type="button" onClick={onRemove} aria-label={`Delete ${material.title}`}>Delete</button>
    </div>
  </li>
}

export function Materials({ courses, coursesLoading, coursesError, retryCourses, csrf }: {
  courses: Course[]
  coursesLoading: boolean
  coursesError: string
  retryCourses: () => void
  csrf: string
}) {
  const params = useWorkspaceQuery()
  const courseId = params.get('course_id') ?? ''
  const topicId = params.get('topic_id') ?? ''
  const type = materialTypes.find(value => value === params.get('file_type')) ?? ''
  const input = (params.get('q') ?? '').slice(0, 120)
  const [search, setSearch] = useState(input.trim())
  const [revision, setRevision] = useState(0)
  const [preview, setPreview] = useState<Material | null>(null)
  const [removing, setRemoving] = useState<Material | null>(null)
  const [message, setMessage] = useState('')
  const status = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 180)
    return () => window.clearTimeout(timer)
  }, [input])
  useEffect(() => {
    if (message) status.current?.focus()
  }, [message, revision])

  const query = new URLSearchParams()
  if (courseId) query.set('course_id', courseId)
  if (topicId) query.set('topic_id', topicId)
  if (type) query.set('file_type', type)
  if (search) query.set('q', search)
  const materials = useResource<Material[]>('/materials?' + query, revision)
  const topicList = useResource<CourseDetail>(courseId ? '/courses/' + courseId : null, revision)
  const topics = topicList.state === 'ready' ? topicList.data.topics : []
  const filtersActive = Boolean(courseId || topicId || type || input)
  const uploadLink = materialsPath + '/upload' + (courseId ? materialsFor(courseId, topicId || undefined).slice(materialsPath.length) : '')

  function clearFilters() {
    updateWorkspaceQuery({ course_id: '', topic_id: '', file_type: '', q: '' })
  }

  return <>
    <PageHead title="Learning materials" detail="Find and organize resources for your courses."
      actions={<WorkspaceLink className="button primary-button" href={uploadLink}><Plus size={17} aria-hidden="true" /> Upload material</WorkspaceLink>} />
    <Sheet title="Find a material" aside={<div className="sheet-controls material-filters" role="group" aria-label="Filter learning materials">
      <label className="course-field"><span>Search by title</span>
        <span className="course-search-input"><Search size={17} aria-hidden="true" />
          <input type="search" name="q" maxLength={120} value={input} onChange={event => updateWorkspaceQuery({ q: event.target.value }, true)} placeholder="Find a material…" />
        </span>
      </label>
      <Field label="Course">
        <select value={courseId} disabled={coursesLoading || !!coursesError} onChange={event => updateWorkspaceQuery({ course_id: event.target.value, topic_id: '' })}>
          <option value="">All courses</option>
          {courses.map(course => <option key={course.id} value={course.id}>{course.code} · {course.name}{course.status === 'archived' ? ' (archived)' : ''}</option>)}
        </select>
      </Field>
      <Field label="Weekly topic">
        <select value={topicId} disabled={!courseId || topicList.state !== 'ready'} onChange={event => updateWorkspaceQuery({ topic_id: event.target.value })}>
          <option value="">{!courseId ? 'Pick a course' : topicList.state === 'loading' ? 'Loading topics…' : 'All topics'}</option>
          {topics.map(topic => <option key={topic.id} value={topic.id}>Week {topic.week} · {topic.title}{topic.archived_at ? ' (archived)' : ''}</option>)}
        </select>
      </Field>
      <Field label="File type"><select value={type} onChange={event => updateWorkspaceQuery({ file_type: event.target.value })}>
        <option value="">All file types</option>{materialTypes.map(kind => <option key={kind} value={kind}>{kind.toUpperCase()}</option>)}
      </select></Field>
    </div>}>
      {coursesError && <p className="course-error" role="alert">{coursesError} <button type="button" className="plain-button" onClick={retryCourses}>Try again</button></p>}
      {courseId && topicList.state === 'error' && <p className="course-error" role="alert">{topicList.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Retry weekly topics</button></p>}
      {message && <p className="course-notice" role="status" ref={status} tabIndex={-1}>{message}</p>}
      <div className="list-head">
        <p role="status">{materials.state === 'ready' ? `${materials.data.length} ${materials.data.length === 1 ? 'material' : 'materials'}` : materials.state === 'loading' ? 'Loading materials…' : 'Materials unavailable'}</p>
        {filtersActive && <button className="plain-button" type="button" onClick={clearFilters}>Clear filters</button>}
      </div>
      {materials.state === 'error' && <p className="course-error" role="alert">{materials.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>}
      {materials.state === 'ready' && (materials.data.length
        ? <ul aria-label="Learning materials list">{materials.data.map(material => (
          <MaterialRow key={material.id} material={material} onPreview={() => setPreview(material)} onRemove={() => setRemoving(material)} />
        ))}</ul>
        : <div className="list-empty">
          <FileText size={30} strokeWidth={1.5} aria-hidden="true" />
          <h3>{filtersActive ? 'No matching materials' : 'No learning materials yet'}</h3>
          <p>{filtersActive ? 'Try another title or adjust the filters.' : 'Upload a file to add the first resource to your library.'}</p>
        </div>)}
    </Sheet>
    {preview && <Dialog title={preview.title} className="material-preview" onClose={() => setPreview(null)}>
      <a className="text-link" href={materialFile(preview.id)} download={preview.original_filename}><Download size={16} aria-hidden="true" /> Download PDF</a>
      <iframe src={materialFile(preview.id, true)} title={`PDF preview of ${preview.title}`} />
    </Dialog>}
    {removing && <ConfirmCourseAction title="Delete material?" label="Delete material"
      description={`“${removing.title}” and its uploaded file will be permanently removed.`}
      close={() => setRemoving(null)} operation={async () => {
        await deleteMaterial(csrf, removing.id)
        setRemoving(null)
        setMessage('Material deleted.')
        setRevision(value => value + 1)
      }} />}
  </>
}
