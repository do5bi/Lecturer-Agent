import { useEffect, useState } from 'react'
import { apiJson, ApiError, errorMessage } from './api'

export type BrowserSession = {
  user: { id: string; display_name: string; email: string; role: 'lecturer' | 'student' }
  csrf_token: string
}

export function useSession() {
  const [session, setSession] = useState<BrowserSession | null>(null)
  const [loading, setLoading] = useState(true)
  const [sessionError, setSessionError] = useState('')
  const [sessionNotice, setSessionNotice] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const request = new AbortController()
    function expire() {
      setSession(null)
      setSessionError('Your session ended. Sign in to continue.')
    }
    window.addEventListener('lecturer-agent-session-expired', expire)
    void apiJson<BrowserSession>('/auth/session', { signal: request.signal })
      .then(value => { if (!request.signal.aborted) setSession(value) })
      .catch(error => {
        if (!request.signal.aborted && !(error instanceof ApiError && error.status === 401)) setSessionError(errorMessage(error))
      })
      .finally(() => { if (!request.signal.aborted) setLoading(false) })
    return () => { request.abort(); window.removeEventListener('lecturer-agent-session-expired', expire) }
  }, [attempt])

  async function signIn(email: string, password: string) {
    const value = await apiJson<BrowserSession>('/auth/login', {
      method: 'POST', headers: { 'X-Lecturer-Request': '1' }, body: JSON.stringify({ email, password }),
    })
    setSessionError('')
    setSessionNotice('')
    setSession(value)
  }

  async function signOut() {
    if (!session) return
    try {
      await apiJson('/auth/logout', { method: 'POST', headers: { 'X-CSRF-Token': session.csrf_token } })
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
    }
    setSession(null)
    setSessionError('')
  }

  function retry() {
    setLoading(true)
    setSessionError('')
    setAttempt(current => current + 1)
  }

  function updateProfile(user: BrowserSession['user']) {
    setSession(current => current && current.user.id === user.id ? { ...current, user } : current)
  }

  function passwordChanged() {
    setSession(null)
    setSessionError('')
    setSessionNotice('Password changed. Sign in with your new password.')
  }

  return { session, loading, sessionError, sessionNotice, signIn, signOut, retry, updateProfile, passwordChanged }
}
