import { useState, type FormEvent } from 'react'
import { ArrowRight, LockKeyhole, Network } from 'lucide-react'
import { errorMessage } from '../../app/api'

export function LecturerSignIn({ signIn, loading, notice, retry }: {
  signIn: (email: string, password: string) => Promise<void>
  loading: boolean
  notice: string
  retry?: () => void
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await signIn(String(form.get('email')), String(form.get('password')))
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  return <main className="sign-in">
    <div className="sign-in-card panel">
      <div className="sign-in-brand"><span className="brand-mark"><Network size={22} /></span><strong>Lecturer Agent</strong></div>
      <div className="section-kicker"><LockKeyhole size={14} /> Lecturer access</div>
      <h1>Sign in to your workspace</h1>
      {loading ? <p role="status">Checking your session…</p> : <>
        {notice && <div className="course-notice" role="status"><span>{notice}</span>{retry && <button className="plain-button" type="button" onClick={retry}>Check again</button>}</div>}
        <form className="course-form" onSubmit={submit}>
          <label className="course-field"><span>Email address</span><input type="email" name="email" autoComplete="username" required maxLength={254} /></label>
          <label className="course-field"><span>Password</span><input type="password" name="password" autoComplete="current-password" required maxLength={128} /></label>
          {error && <p className="course-error" role="alert">{error}</p>}
          <button className="button primary-button" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'} <ArrowRight size={16} /></button>
        </form>
      </>}
    </div>
  </main>
}
