import { useEffect, useRef, useState } from 'react'
import { errorMessage } from '../../app/api'
import { getPreferences, type Appearance, type Preferences, writeWorkspace } from './workspaceApi'

export function useAppearance(appearance: Appearance, active = true) {
  useEffect(() => {
    if (!active) return
    const system = window.matchMedia('(prefers-color-scheme: dark)')
    function apply() {
      document.documentElement.dataset.theme = appearance === 'system' ? (system.matches ? 'dark' : 'light') : appearance
    }
    apply()
    if (appearance !== 'system') return
    system.addEventListener('change', apply)
    return () => system.removeEventListener('change', apply)
  }, [active, appearance])
}

export function useLecturerSettings(csrf: string) {
  const [preferences, setPreferences] = useState<Preferences>()
  const [error, setError] = useState('')
  const [savedSection, setSavedSection] = useState<'appearance' | 'notifications'>()
  const [savedSounds, setSavedSounds] = useState(false)
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const saving = useRef(false)
  useEffect(() => {
    const controller = new AbortController()
    getPreferences(controller.signal).then(value => {
      if (controller.signal.aborted) return
      setPreferences(value)
      setSavedSounds(value.sounds)
    }).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause))
    })
    return () => controller.abort()
  }, [attempt])

  useEffect(() => {
    if (!savedSection) return
    const timeout = window.setTimeout(() => setSavedSection(undefined), 3800)
    return () => window.clearTimeout(timeout)
  }, [savedSection])

  async function save(changes: Partial<Preferences>) {
    if (saving.current || !preferences) return
    saving.current = true
    setBusy(true)
    setError('')
    setSavedSection(undefined)
    setPreferences({ ...preferences, ...changes })
    try {
      const updated = await writeWorkspace<Preferences>('/preferences', csrf, 'PATCH', changes)
      setPreferences(updated)
      setSavedSounds(updated.sounds)
      setSavedSection(changes.appearance !== undefined ? 'appearance' : 'notifications')
    } catch (cause) {
      setPreferences(preferences)
      setError(errorMessage(cause))
    } finally {
      saving.current = false
      setBusy(false)
    }
  }

  function retry() { setError(''); setAttempt(value => value + 1) }

  return { preferences, busy, error, save, retry, savedSection, savedSounds }
}
