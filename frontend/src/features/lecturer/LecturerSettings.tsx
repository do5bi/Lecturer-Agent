import { useId, useState, type FormEvent } from 'react'
import { Check, Eye, EyeOff, Monitor, Moon, Sun } from 'lucide-react'
import { errorMessage } from '../../app/api'
import type { BrowserSession } from '../../app/session'
import { switchAppearance } from '../../app/shell/ThemeToggle'
import type { useLecturerSettings } from './useLecturerSettings'
import { type Appearance, writeWorkspace } from './workspaceApi'

const appearanceOptions = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
] as const

export function AppearanceOptions({ value, disabled, onChange }: {
  value?: Appearance; disabled: boolean; onChange: (value: Appearance, origin: HTMLElement) => void
}) {
  return <div className="segmented account-choice" role="group" aria-label="Color theme">
    {appearanceOptions.map(option => (
      <button key={option.value} type="button" aria-pressed={value === option.value} aria-disabled={disabled}
        onClick={event => { if (!disabled && value !== option.value) onChange(option.value, event.currentTarget) }}>
        <option.icon size={15} aria-hidden="true" />{option.label}
        {value === option.value && <Check size={14} aria-hidden="true" />}
      </button>
    ))}
  </div>
}

function ProfileForm({ session, onProfile }: {
  session: BrowserSession; onProfile: (user: BrowserSession['user']) => void
}) {
  const [name, setName] = useState(session.user.display_name)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy || name.trim() === session.user.display_name) return
    setMessage('')
    setError('')
    setBusy(true)
    try {
      const user = await writeWorkspace<BrowserSession['user']>('/profile', session.csrf_token, 'PATCH', { display_name: name })
      onProfile(user)
      setName(user.display_name)
      setMessage('Profile updated.')
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setBusy(false)
    }
  }

  return <form className="account-form" onSubmit={submit}>
    <label>Full name<input name="display_name" autoComplete="name" required maxLength={120} value={name}
      onChange={event => { setName(event.target.value); setMessage('') }} /></label>
    <div className="account-readonly">
      <p id="profile-readonly-label">Read-only account details</p>
      <dl className="account-profile" aria-labelledby="profile-readonly-label">
        <div><dt>Email address</dt><dd>{session.user.email}</dd></div>
        <div><dt>Role</dt><dd>Lecturer</dd></div>
      </dl>
    </div>
    <div className="account-action"><button type="submit" className="button secondary-button"
      aria-disabled={busy || name.trim() === session.user.display_name}>Save profile</button>
      <SaveFeedback message={message} />
      {error && <span className="course-error" role="alert">{error}</span>}
    </div>
  </form>
}

export function SaveFeedback({ message }: { message?: string }) {
  return <span className="account-saved" role="status">
    {message && <><Check size={15} aria-hidden="true" />{message}</>}
  </span>
}

export function PasswordField({ name, label, current = false, help }: {
  name: string; label: string; current?: boolean; help?: string
}) {
  const id = useId()
  const [visible, setVisible] = useState(false)
  const Icon = visible ? EyeOff : Eye
  return <div className="account-password">
    <label htmlFor={id}>{label}</label>
    <div className="account-password-input">
      <input id={id} name={name} type={visible ? 'text' : 'password'} autoComplete={current ? 'current-password' : 'new-password'}
        autoCapitalize="none" spellCheck={false} required minLength={current ? undefined : 12} maxLength={128}
        aria-describedby={help ? id + '-help' : undefined} />
      <button className="icon-button" type="button" aria-label={(visible ? 'Hide ' : 'Show ') + label.toLowerCase()}
        aria-controls={id} onClick={() => setVisible(value => !value)}><Icon size={18} aria-hidden="true" /></button>
    </div>
    {help && <p className="account-help" id={id + '-help'}>{help}</p>}
  </div>
}

function PasswordForm({ csrf, onChanged }: { csrf: string; onChanged: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const body = Object.fromEntries(new FormData(form))
    if (body.new_password !== body.confirmation) { setError('The new passwords do not match.'); return }
    setError('')
    setBusy(true)
    try {
      await writeWorkspace('/password', csrf, 'POST', body)
      form.reset()
      onChanged()
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setBusy(false)
    }
  }

  return <form className="account-form" onSubmit={submit}>
    <PasswordField name="current_password" label="Current password" current />
    <PasswordField name="new_password" label="New password" help="Use at least 12 characters." />
    <PasswordField name="confirmation" label="Confirm new password" />
    {error && <span className="course-error" role="alert">{error}</span>}
    <div className="account-action"><button type="submit" className="button secondary-button" disabled={busy}>
      {busy ? 'Changing password…' : 'Change password'}
    </button></div>
  </form>
}

const notificationOptions = [
  ['recommendations', 'Teaching recommendations', 'High-priority findings and resolved recommendations.'],
  ['mission_deadlines', 'Learning mission deadlines', 'Upcoming published deadlines and drafts that need review.'],
  ['course_activity', 'Course activity', 'Recently published learning missions.'],
  ['sounds', 'Notification sounds', 'Play a short tone for new alerts while this tab is open.'],
] as const

export function LecturerSettings({ session, settings, onProfile, onPasswordChanged }: {
  session: BrowserSession; settings: ReturnType<typeof useLecturerSettings>
  onProfile: (user: BrowserSession['user']) => void; onPasswordChanged: () => void
}) {
  const { preferences, error, busy, save, retry, savedSection } = settings
  return <section className="lecturer-account" aria-labelledby="workspace-title">
    <header className="account-heading"><h1 id="workspace-title" tabIndex={-1}>Settings</h1></header>
    <section className="account-section" aria-labelledby="account-profile-title">
      <h2 id="account-profile-title">Profile</h2><ProfileForm session={session} onProfile={onProfile} />
    </section>
    <section className="account-section" aria-labelledby="account-appearance-title">
      <h2 id="account-appearance-title">Appearance</h2>
      <div className="account-preference">
        <AppearanceOptions value={preferences?.appearance} disabled={!preferences || busy}
          onChange={(value, origin) => switchAppearance(value, origin, appearance => void save({ appearance }))} />
        <SaveFeedback message={savedSection === 'appearance' ? 'Appearance saved.' : undefined} />
      </div>
    </section>
    <section className="account-section" aria-labelledby="account-notification-title">
      <h2 id="account-notification-title">Notifications</h2>
      <div className="account-toggles">
        {notificationOptions.map(([field, label, help]) => (
          <label key={field} className="account-toggle">
            <span><strong id={'setting-label-' + field}>{label}</strong><small id={'setting-' + field}>{help}</small></span>
            <span className="account-switch">
              <input type="checkbox" role="switch" checked={!!preferences?.[field]} disabled={!preferences} aria-disabled={busy}
                aria-labelledby={'setting-label-' + field} aria-describedby={'setting-' + field}
                onClick={event => { if (busy) event.preventDefault() }}
                onChange={event => { if (!busy) void save({ [field]: event.target.checked }) }} />
              <span className="account-switch-track" aria-hidden="true" />
            </span>
          </label>
        ))}
        <SaveFeedback message={savedSection === 'notifications' ? 'Notification preferences saved.' : undefined} />
        {error && <p className="course-error" role="alert">{error} <button type="button" className="plain-button" onClick={retry}>Reload preferences</button></p>}
      </div>
    </section>
    <section className="account-section" aria-labelledby="account-security-title">
      <div><h2 id="account-security-title">Account &amp; security</h2><p>Changing your password signs you out of all sessions.</p></div>
      <PasswordForm csrf={session.csrf_token} onChanged={onPasswordChanged} />
    </section>
  </section>
}
