import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, ChevronRight, RotateCcw, ShieldCheck } from 'lucide-react'
import { ConfirmCourseAction, Field } from './CourseForms'
import { useResource } from './courseApi'
import type { MissionCourseProps } from './MissionEditor'
import { activityLabels, assistance, policiesFor, policyEndpoint, restorePolicies, savePolicy,
  type Assistance, type CoursePolicies, type Policy, type PolicyEdit } from './policyApi'
import { selectRoute, useWorkspaceQuery, WorkspaceLink } from './routes'
import { Pill } from './ui'
import { Sheet } from '../../app/shell/Sheet'
import './academic-policies.css'

const timestamp = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const protection = 'Official quizzes, midterms, and finals have an effective level of Disabled in the MVP.'
const levels = Object.keys(assistance) as Assistance[]

function PolicyLevel({ policy }: { policy: Policy }) {
  const chosen = policy.configured_level ?? policy.recommended_level
  const label = chosen && assistance[chosen]
  return <div className="policy-level">
    <Pill tone={label ? label.tone : 'neutral'}>{label ? label.label : 'Not configured'}</Pill>
    {policy.effective.level !== chosen
      ? <small>Effective: {assistance[policy.effective.level].label}</small>
      : !policy.configured_level && <small>Recommended default</small>}
  </div>
}

function PolicyDate({ updated }: { updated: string | null }) {
  return updated ? <time dateTime={updated}>{timestamp.format(new Date(updated))}</time> : <span>Never updated</span>
}

function PolicyEditor({ policy, csrf, onSaved }: { policy: Policy; csrf: string; onSaved: () => void }) {
  const initial = policy.configured_level ?? policy.recommended_level ?? ''
  const [level, setLevel] = useState<Assistance | ''>(initial)
  const [explanation, setExplanation] = useState(policy.explanation)
  const [instructions, setInstructions] = useState(policy.instructions)
  const [pending, setPending] = useState<PolicyEdit | null>(null)
  const dirty = level !== initial || explanation !== policy.explanation || instructions !== policy.instructions

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (level) setPending({ level, explanation, instructions })
  }

  const activity = activityLabels[policy.activity]
  return <>
    <form className="course-form policy-form" onSubmit={submit} autoComplete="off">
      <Field label="AI assistance level" hint={level ? assistance[level].description : 'Choose one of the four assistance levels.'}>
        <select name="level" required value={level} onChange={event => setLevel(event.target.value as Assistance | '')}>
          <option value="" disabled>Choose an assistance level</option>
          {levels.map(value => <option key={value} value={value}>{assistance[value].label}</option>)}
        </select>
      </Field>
      <Field label="Policy explanation (optional)">
        <textarea name="explanation" rows={3} maxLength={2000} value={explanation} onChange={event => setExplanation(event.target.value)} />
      </Field>
      <Field label="Instructions for future agents (optional)">
        <textarea name="instructions" rows={4} maxLength={4000} value={instructions} onChange={event => setInstructions(event.target.value)} />
      </Field>
      <div className="form-actions">
        <button type="submit" className="button primary-button">Review changes</button>
        <WorkspaceLink className="button secondary-button" href={policiesFor(policy.course_id)}>Cancel</WorkspaceLink>
      </div>
    </form>
    {pending && <ConfirmCourseAction
      title={policy.protected_assessment ? 'Confirm protected assessment change' : 'Confirm policy change'}
      description={activity + ' will be configured as ' + assistance[pending.level].label + '.'
        + (policy.protected_assessment ? ' The effective level remains Disabled in the MVP.' : '')}
      label="Save policy" close={() => setPending(null)}
      operation={async () => { await savePolicy(policy, pending, csrf); onSaved() }} />}
  </>
}

export function AcademicPolicies({ courses, loading, error, retry, csrf, selectedCourseId }: MissionCourseProps & { csrf: string; selectedCourseId?: string }) {
  const params = useWorkspaceQuery()
  const courseId = params.get('course_id') ?? selectedCourseId ?? courses[0]?.id ?? ''
  const activity = params.get('activity')
  const [revision, setRevision] = useState(0)
  const resource = useResource<CoursePolicies>(courseId ? policyEndpoint(courseId) : null, revision)
  const [restoring, setRestoring] = useState(false)
  const [notice, setNotice] = useState<{ courseId: string; text: string } | null>(null)
  const noticeRef = useRef<HTMLParagraphElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const data = resource.state === 'ready' ? resource.data : null
  const policy = data?.policies.find(item => item.activity === activity)
  const archived = data?.course_status === 'archived'
  const activeNotice = notice?.courseId === courseId && !activity ? notice.text : ''

  useEffect(() => { if (activeNotice) noticeRef.current?.focus() }, [activeNotice])
  useEffect(() => { if (policy?.activity) headingRef.current?.focus() }, [policy?.activity])

  const head = <>
    {policy && <WorkspaceLink className="course-back" href={policiesFor(courseId)}>
      <ArrowLeft size={16} aria-hidden="true" /> Academic policies
    </WorkspaceLink>}
    <header className="policies-heading">
      <div><h1 id="workspace-title" tabIndex={-1} ref={headingRef}>{policy ? activityLabels[policy.activity] : 'Academic policies'}</h1>
        <p>{policy ? courses.find(course => course.id === courseId)?.name : 'Set AI assistance levels for each course. The student Personal Agent applies the Lecture Revision level: Full Assistance uses the local model, Guided Hints and Conceptual Guidance give a fixed prompt without the model, and Disabled turns the agent off. Levels for other activities are saved but not yet applied by any agent.'}</p></div>
      {!policy && data && !archived && <button type="button" className="button secondary-button" onClick={() => setRestoring(true)}>
        <RotateCcw size={16} aria-hidden="true" /> Restore defaults
      </button>}
    </header>
    {!policy && !!courses.length && <div className="policies-course">
      <Field label="Course"><select name="course" disabled={loading} value={courseId} onChange={event => {
        setNotice(null)
        setRestoring(false)
        selectRoute(policiesFor(event.target.value))
      }}>
        {!courses.some(course => course.id === courseId) && <option value={courseId}>Select a course</option>}
        {courses.map(course => <option key={course.id} value={course.id}>
          {course.code} · {course.name}{course.status === 'archived' ? ' (archived)' : ''}
        </option>)}
      </select></Field>
    </div>}
    {activeNotice && <p className="course-notice" role="status" ref={noticeRef} tabIndex={-1}>{activeNotice}</p>}
  </>
  const listed = !error && !loading && !!data && !policy

  return <section className="policies-page">
    {!listed && head}
    {error ? <p className="course-error" role="alert">{error} <button type="button" className="plain-button" onClick={retry}>Try again</button></p>
      : loading || (courseId && resource.state === 'loading' && !data) ? <p role="status">Loading policies…</p>
      : resource.state === 'error' && !data ? <p className="course-error" role="alert">{resource.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>
      : !data ? <p className="course-notice">Create a course to configure academic policies.</p>
      : <>
        {policy && (archived || policy.protected_assessment) && <p className="policy-integrity">
          <ShieldCheck size={19} aria-hidden="true" />
          <span>{archived ? 'This course is archived. Restore it to edit policies. Its effective assistance level is Disabled.' : protection}</span>
        </p>}
        {policy ? <>
          <div className="policy-current"><PolicyLevel policy={policy} /><PolicyDate updated={policy.updated_at} /></div>
          {archived ? <dl className="policy-readout">
            <dt>Policy explanation</dt><dd>{policy.explanation || 'None'}</dd>
            <dt>Instructions for future agents</dt><dd>{policy.instructions || 'None'}</dd>
          </dl> : <PolicyEditor key={policy.activity + ':' + courseId + ':' + policy.revision} policy={policy} csrf={csrf} onSaved={() => {
            setRevision(value => value + 1)
            setNotice({ courseId, text: 'Policy saved.' })
            selectRoute(policiesFor(courseId))
          }} />}
        </> : [false, true].map(protectedAssessment => <Sheet key={String(protectedAssessment)} id={protectedAssessment ? 'policy-protected' : 'policy-learning'}
            top={!protectedAssessment && head} title={protectedAssessment ? 'Protected assessments' : 'Learning and practice'}
            note={archived ? 'This course is archived. Restore it to edit policies. Its effective assistance level is Disabled.'
              : protectedAssessment ? protection : 'Open an activity to change how much help the agent gives.'}>
            <ul className="policy-list">{data.policies.filter(item => item.protected_assessment === protectedAssessment).map(item => <li className="policy-row" key={item.activity}>
              <WorkspaceLink className="policy-activity" href={policiesFor(courseId, item.activity)}>
                {activityLabels[item.activity]} <ChevronRight size={16} aria-hidden="true" />
              </WorkspaceLink>
              <PolicyLevel policy={item} />
              <PolicyDate updated={item.updated_at} />
            </li>)}</ul>
          </Sheet>)}
      </>}
    {restoring && <ConfirmCourseAction title="Restore recommended defaults?" label="Restore defaults"
      description="This clears all custom assistance levels, explanations, and instructions for this course."
      close={() => setRestoring(false)} operation={async () => {
        await restorePolicies(courseId, csrf)
        setRevision(value => value + 1)
        setNotice({ courseId, text: 'Recommended defaults restored.' })
        setRestoring(false)
      }} />}
  </section>
}
