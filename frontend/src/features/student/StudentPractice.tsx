import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, apiJson, errorMessage } from '../../app/api'
import { WorkspaceLink } from '../lecturer/routes'
import { coursePath, formatDate, writeStudent, type Attempt, type Course, type Mission, type Quiz } from './api'
import { Sheet } from '../../app/shell/Sheet'
import { Courses, MissionList, PageTitle, Panel, ResourcePage } from './StudentPages'

function AttemptResult({ attempt }: { attempt: Attempt }) {
  return <div className="student-stack">
    <p role="status"><strong>{attempt.score} of {attempt.total} correct</strong> · Demo practice</p>
    <ol className="student-feedback">{attempt.feedback.map(({ question, correct, selected, explanation }) => <li key={question.id}>
      <strong>{question.prompt}</strong>
      <p>{selected === correct ? 'Correct' : 'Incorrect'} · Your answer: {question.options[selected]}</p>
      {selected !== correct && <p>Correct answer: {question.options[correct]}</p>}
      <p>{explanation}</p>
    </li>)}</ol>
  </div>
}

function QuizForm({ quiz, courseId, csrf, onComplete }: { quiz: Quiz; courseId: string; csrf: string; onComplete: () => void }) {
  const [result, setResult] = useState<Attempt>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const attempt = useRef<{ id: string; answers: string } | undefined>(undefined)
  const sending = useRef(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (sending.current) return
    const form = new FormData(event.currentTarget)
    const answers = Object.fromEntries(quiz.questions.map(question => [question.id, Number(form.get(question.id))]))
    const snapshot = JSON.stringify(answers)
    if (attempt.current?.answers !== snapshot) attempt.current = { id: crypto.randomUUID(), answers: snapshot }
    sending.current = true
    setBusy(true)
    setError('')
    try {
      setResult(await writeStudent<Attempt>(coursePath(courseId) + '/practice/' + quiz.id + '/attempts', csrf, 'POST',
        { attempt_id: attempt.current.id, answers }))
      onComplete()
    } catch (failure) { setError(errorMessage(failure)) }
    finally { sending.current = false; setBusy(false) }
  }

  return <Sheet title={quiz.title} note={quiz.instructions} actions={<span className="pill tone-watch">Demo practice quiz</span>}>
    {result ? <><AttemptResult attempt={result} /><button className="button secondary-button" onClick={() => {
      attempt.current = undefined
      setResult(undefined)
    }}>Practice again</button></> : <form className="student-stack" onSubmit={submit}>
      {quiz.questions.map(question => <fieldset className="student-question" key={question.id}>
        <legend>{question.prompt}</legend>
        {question.options.map((option, index) => <label key={option}>
          <input type="radio" name={question.id} value={index} required /> {option}
        </label>)}
      </fieldset>)}
      {error && <p role="alert" className="course-error">{error}</p>}
      <button className="button primary-button" disabled={busy}>{busy ? 'Scoring…' : 'Submit answers'}</button>
    </form>}
  </Sheet>
}

function AttemptHistory({ items }: { items: Attempt[] }) {
  return items.length ? <ul className="student-topics">{items.map(item => <li key={item.id}><details>
    <summary>{formatDate(item.submitted_at)} · {item.score}/{item.total} · Demo practice</summary>
    <AttemptResult attempt={item} />
  </details></li>)}</ul> : <p>No practice attempts yet.</p>
}

export function StudentPractice({ courseId, csrf }: { courseId: string; csrf: string }) {
  const [revision, setRevision] = useState(0)
  const base = coursePath(courseId) + '/practice'
  return <>
    <ResourcePage<Quiz[]> path={base}>{items => items.length ? items.map(quiz => <QuizForm key={quiz.id} quiz={quiz}
      courseId={courseId} csrf={csrf} onComplete={() => setRevision(value => value + 1)} />) : <Sheet title="Available quizzes"><p>No practice quizzes are available for this course.</p></Sheet>}</ResourcePage>
    <Sheet title="Attempt history" note="Your earlier answers, with the explanation of each question.">
      <ResourcePage<Attempt[]> key={revision} path={base + '/attempts'}>{items => <AttemptHistory items={items} />}</ResourcePage>
    </Sheet>
  </>
}

type Estimate = {
  notice: string
  as_of: string
  data_provenance?: string[]
  concepts: { id: string; name: string; mastery: number | null; level: string; attempts: number }[]
  suggestions: string[]
}

async function loadProgress(courseId: string, signal: AbortSignal) {
  try { return await apiJson<Estimate>(coursePath(courseId) + '/progress', { signal }) }
  catch (failure) {
    if (failure instanceof ApiError && failure.status === 404 && failure.detail === 'Not Found') return null
    throw failure
  }
}

export function StudentProgress({ courseId }: { courseId: string }) {
  const [estimate, setEstimate] = useState<Estimate | null>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const request = useRef<AbortController>(null)
  useEffect(() => () => request.current?.abort(), [])

  async function viewEstimates() {
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    setError('')
    setBusy(true)
    try { setEstimate(await loadProgress(courseId, controller.signal)) }
    catch (failure) { if (!controller.signal.aborted) setError(errorMessage(failure)) }
    finally { if (!controller.signal.aborted) setBusy(false) }
  }

  const base = coursePath(courseId)
  return <>
    <Sheet title="Mission milestones" note="Every mission of this course and where you stand."><ResourcePage<Mission[]> path={base + '/missions'}>{items => <MissionList items={items} />}</ResourcePage></Sheet>
    <Sheet title="Practice results" note="Your practice attempts and scores."><ResourcePage<Attempt[]> path={base + '/practice/attempts'}>{items => <AttemptHistory items={items} />}</ResourcePage></Sheet>
    <Sheet title="Estimated mastery" note="Mastery estimates are separate from official grades.">
      {estimate === undefined && <button className="button primary-button" disabled={busy} onClick={() => void viewEstimates()}>{busy ? 'Checking…' : 'Check for estimates'}</button>}
      {estimate === null && <p>Personal mastery estimates are unavailable on this server.</p>}
      {error && <p role="alert" className="course-error">{error}</p>}
      {estimate && <>
        <p>{estimate.notice}</p>
        {estimate.data_provenance?.length ? <p>Evidence sources: {estimate.data_provenance.join(', ')}</p> : null}
        {estimate.concepts.length ? <ul className="student-rows">{estimate.concepts.map(item => <li key={item.id}>
          <div><strong>{item.name}</strong><p>{item.mastery === null ? 'Not assessed' : item.level.replaceAll('_', ' ')} · {item.attempts} attempts</p></div>
          {item.mastery !== null && <div className="student-mastery"><meter min={0} max={1} value={item.mastery} aria-label={item.name + ' estimated mastery'} />
            <span>{Math.round(item.mastery * 100)}%</span></div>}
        </li>)}</ul> : <p>No concepts have been assessed.</p>}
        {estimate.suggestions.length > 0 && <ul className="student-bullets">{estimate.suggestions.map((item, index) => <li key={index}>{item}</li>)}</ul>}
      </>}
    </Sheet>
  </>
}

export function ProgressIndex() {
  return <><PageTitle title="Learning progress" detail="Choose a course to see activity, practice results, and any available estimates." />
    <Panel title="Your courses"><ResourcePage<Course[]> path="/student/courses">{items => items.length
      ? <ul className="student-rows">{items.map(item => <li key={item.id}><strong>{item.code} · {item.name}</strong>
        <WorkspaceLink className="button primary-button" href={coursePath(item.id) + '/progress'}>View progress</WorkspaceLink></li>)}</ul>
      : <Courses courses={items} />}</ResourcePage></Panel>
  </>
}
