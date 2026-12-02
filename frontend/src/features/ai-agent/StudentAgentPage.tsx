import { useState } from 'react'
import { errorMessage } from '../../app/api'
import { useSession } from '../../app/session'
import { StudentAgent } from './StudentAgent'

export function StudentAgentPage({ courseId }: { courseId: string }) {
  const session = useSession()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  return <main className="student-agent-page">
    {session.loading && <p role="status">Checking your session…</p>}
    {(error || session.sessionError) && <p role="alert">{error || session.sessionError}</p>}
    {!session.loading && !session.session && <form className="student-agent-panel" onSubmit={event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      setBusy(true)
      setError('')
      void session.signIn(String(data.get('email')), String(data.get('password')))
        .catch(failure => setError(errorMessage(failure))).finally(() => setBusy(false))
    }}>
      <h1>Student sign-in</h1>
      <label>Email<input name="email" type="email" autoComplete="username" required /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
      <button disabled={busy}>Sign in</button>
    </form>}
    {session.session && <>
      <button onClick={() => void session.signOut().catch(failure => setError(errorMessage(failure)))}>Sign out</button>
      {session.session.user.role === 'student'
        ? <StudentAgent key={session.session.user.id} courseId={courseId} csrf={session.session.csrf_token} />
        : <p>A student account is required to open this agent.</p>}
    </>}
  </main>
}
