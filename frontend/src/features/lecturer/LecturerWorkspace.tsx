import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import {
  ArrowLeft, ArrowRight, Bell, BookOpen, Check, ChevronDown, ChevronsUpDown, CircleHelp, Command,
  LogOut, Menu, Monitor, Moon, Network, PanelLeftClose, PanelLeftOpen, Search, Settings, Sun, X,
} from 'lucide-react'
import { useSession, type BrowserSession } from '../../app/session'
import { errorMessage } from '../../app/api'
import { activityIcons, Dashboard } from './Dashboard'
import { CourseIndex, CoursePage } from './Courses'
import { AcademicPolicies } from './AcademicPolicies'
import { CentralAgent } from './CentralAgent'
import { agentFor, agentPath } from './agentApi'
import { policiesFor, policiesPath } from './policyApi'
import { Materials } from './Materials'
import { MissionEditor } from './MissionEditor'
import { MissionLibrary, MissionPage } from './Missions'
import { missionPath, missionsFor, missionsPath } from './missionApi'
import { StudentDirectory, StudentEnrollment, StudentProfile } from './Students'
import { enrollPath, profilePath, studentsFor, studentsPath } from './enrollmentApi'
import { MaterialEditor } from './MaterialEditor'
import { materialsFor, materialsPath } from './materialApi'
import { clearCourseDraft, CourseFormPage, coursePath, coursesPath } from './CourseForms'
import { useResource, type Course, type CourseDetail } from './courseApi'
import { LecturerSignIn } from './LecturerSignIn'
import { activity, demoSnapshot } from './demo'
import { destinations, navigation, overviewPath, selectRoute, useWorkspacePath, WorkspaceLink } from './routes'
import { Dialog, Pill } from './ui'

const appearanceOptions = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
] as const

type Appearance = typeof appearanceOptions[number]['value']
type Panel = 'course' | 'notifications' | 'profile'
const initialUnread = activity.filter(item => item.unread).map(item => item.id)

type Connection = 'checking' | 'connected' | 'unavailable'

function readLocal(key: string) {
  try { return localStorage.getItem(key) } catch { return null }
}

function saveLocal(key: string, value: string) {
  try { localStorage.setItem(key, value) } catch { /* The current session remains usable. */ }
}

function useAppearance() {
  const [appearance, setAppearance] = useState<Appearance>(() => {
    const saved = readLocal('lecturer-agent-appearance')
    return saved === 'light' || saved === 'dark' ? saved : 'system'
  })
  useEffect(() => {
    const system = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => {
      document.documentElement.dataset.theme = appearance === 'system' ? (system.matches ? 'dark' : 'light') : appearance
    }
    apply()
    saveLocal('lecturer-agent-appearance', appearance)
    if (appearance !== 'system') return
    system.addEventListener('change', apply)
    return () => system.removeEventListener('change', apply)
  }, [appearance])
  return [appearance, setAppearance] as const
}

function useConnection() {
  const [connection, setConnection] = useState<Connection>('checking')
  useEffect(() => {
    const lifetime = new AbortController()
    async function refresh() {
      try {
        const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(5000)])
        const response = await fetch('/api/v1/health', { signal, cache: 'no-store' })
        const body = response.ok ? await response.json() : null
        if (!lifetime.signal.aborted) setConnection(body?.status === 'ok' && body?.database === 'reachable' ? 'connected' : 'unavailable')
      } catch {
        if (!lifetime.signal.aborted) setConnection('unavailable')
      }
    }
    void refresh()
    const interval = window.setInterval(refresh, 30_000)
    return () => { lifetime.abort(); window.clearInterval(interval) }
  }, [])
  return connection
}

function Navigation({ path, onNavigate }: { path: string, onNavigate?: () => void }) {
  return <nav aria-label="Lecturer navigation" className="sidebar-nav">
    {navigation.map(group => <div className="nav-group" key={group.label}>
      <p>{group.label}</p>
      {group.items.map(item => {
        const active = path === item.href || (item.href !== overviewPath && path.startsWith(item.href + '/'))
        return <WorkspaceLink className={active ? 'nav-link is-active' : 'nav-link'} key={item.href}
          href={item.href} aria-label={item.label} aria-current={active ? 'page' : undefined}
          title={item.label} onClick={onNavigate}>
          <item.icon size={18} /><span>{item.label}</span>
        </WorkspaceLink>
      })}
    </div>)}
  </nav>
}

function SearchDialog({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(-1)
  const resultsId = useId()
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const results = words.length
    ? destinations.filter(destination => {
      const searchable = `${destination.label} ${destination.description ?? ''}`.toLowerCase().replace(/\bpolicies\b/g, 'policies policy')
      return words.every(word => searchable.includes(word))
    })
    : destinations.slice(0, 5)
  const optionId = (index: number) => `${resultsId}-${index}`

  function activate(index: number) {
    const result = results[index]
    if (!result) return
    onClose()
    selectRoute(result.href)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    activate(active < 0 ? 0 : active)
  }

  function moveActiveResult(event: ReactKeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing || !results.length || (event.key !== 'ArrowDown' && event.key !== 'ArrowUp')) return
    event.preventDefault()
    const next = event.key === 'ArrowDown' ? (active + 1) % results.length : (active <= 0 ? results.length - 1 : active - 1)
    setActive(next)
    document.getElementById(optionId(next))?.scrollIntoView({ block: 'nearest' })
  }

  return <Dialog title="Search workspace" onClose={onClose}>
    <form onSubmit={submit}>
      <label className="search-input"><Search size={19} /><input data-initial-focus type="search" role="combobox"
        aria-label="Search destinations" aria-autocomplete="list" aria-controls={resultsId}
        aria-expanded={results.length > 0} aria-activedescendant={active >= 0 ? optionId(active) : undefined}
        placeholder="Find a page or action…" autoComplete="off" value={query}
        onKeyDown={moveActiveResult} onChange={event => { setQuery(event.target.value); setActive(-1) }} /></label>
      <p className="search-count" aria-live="polite">{words.length ? (results.length ? `${results.length} ${results.length === 1 ? 'matching destination' : 'matching destinations'}` : 'No destinations match.') : 'Suggested destinations'}</p>
      <ul className="search-list" id={resultsId} role="listbox" aria-label="Destinations" hidden={!results.length}>
        {results.map((result, index) => <li key={result.href} id={optionId(index)} role="option" aria-selected={index === active}
          onPointerDown={event => { if (event.pointerType === 'mouse') event.preventDefault() }} onClick={() => activate(index)}>
          <result.icon size={17} aria-hidden="true" /><span>{result.label}</span><ArrowRight size={15} aria-hidden="true" />
        </li>)}
      </ul>
      <button hidden type="submit">Open selected destination</button>
    </form>
  </Dialog>
}

function Upcoming({ path }: { path: string }) {
  const item = destinations.find(destination => destination.href === path)
  const label = item?.label ?? 'Page unavailable'
  const Icon = item?.icon ?? CircleHelp
  const phase = item?.phase
  const description = item?.description ?? 'Choose a destination from the lecturer workspace.'
  return <section className="upcoming panel" aria-labelledby="workspace-title">
    <span className="upcoming-icon"><Icon size={25} /></span>
    {item && <Pill tone="watch">{phase ? `Upcoming · Phase ${phase}` : 'Upcoming feature'}</Pill>}
    <h1 id="workspace-title" tabIndex={-1}>{label}</h1>
    <p>{description}</p>
    <WorkspaceLink className="button secondary-button" href={overviewPath}><ArrowLeft size={15} /> Back to overview</WorkspaceLink>
  </section>
}

type WorkspaceSession = BrowserSession & { user: BrowserSession['user'] & { role: 'lecturer' } }

export function LecturerWorkspace() {
  const auth = useSession()
  const [appearance, setAppearance] = useAppearance()
  const [authError, setAuthError] = useState('')
  if (!auth.session || auth.loading) {
    return <LecturerSignIn signIn={auth.signIn} loading={auth.loading} notice={auth.sessionError} retry={auth.retry} />
  }
  if (auth.session.user.role !== 'lecturer') {
    return <main className="sign-in"><div className="panel sign-in-card">
      <h1>A lecturer account is required</h1>
      <p>Sign out to use a lecturer account in this workspace.</p>
      {authError && <p className="course-error" role="alert">{authError}</p>}
      <button className="button primary-button" onClick={() => void auth.signOut().catch(error => setAuthError(errorMessage(error)))}>Sign out</button>
    </div></main>
  }
  return <AuthenticatedWorkspace key={auth.session.user.id} session={auth.session as WorkspaceSession}
    appearance={appearance} setAppearance={setAppearance} signOut={auth.signOut} />
}

function AuthenticatedWorkspace({ session, appearance, setAppearance, signOut }: {
  session: WorkspaceSession
  appearance: Appearance
  setAppearance: (appearance: Appearance) => void
  signOut: () => Promise<void>
}) {
  const path = useWorkspacePath()
  const activePage = destinations.find(destination => destination.href === path)
  const [revision, setRevision] = useState(0)
  const [notice, setNotice] = useState<{ path: string; message: string } | null>(null)
  const [exitBusy, setExitBusy] = useState(false)
  const [exitError, setExitError] = useState('')
  const coursePreference = 'lecturer-agent-course-' + session.user.id
  const [selectedId, setSelectedId] = useState(() => readLocal(coursePreference))
  const directory = useResource<Course[]>('/courses', revision)
  const activeCourses = directory.state === 'ready' ? directory.data.filter(item => item.status === 'active') : []
  const selectedCourse = activeCourses.find(item => item.id === selectedId)
    ?? activeCourses.find(item => item.id === demoSnapshot.courseId) ?? activeCourses[0]
  const courseDetail = useResource<CourseDetail>(path === overviewPath && selectedCourse ? '/courses/' + selectedCourse.id : null, revision)
  const materialEdit = /^\/lecturer\/materials\/([\da-f-]{36})\/edit$/.exec(path)
  const materialUpload = path === materialsPath + '/upload'
  const missionRoute = /^\/lecturer\/missions\/([\da-f-]{36})(\/edit)?$/.exec(path)
  const missionNew = path === missionsPath + '/new'
  const studentProfile = /^\/lecturer\/students\/([\da-f-]{36})$/.exec(path)
  const courseProps = {
    courses: directory.state === 'ready' ? directory.data : [],
    loading: directory.state === 'loading',
    error: directory.state === 'error' ? directory.message : '',
    retry: () => setRevision(value => value + 1),
    csrf: session.csrf_token,
  }
  const courseRoute = /^\/lecturer\/courses\/([\da-f-]{36})(\/edit)?$/.exec(path)
  const profile = session.user.display_name
  const initials = profile.trim().split(/\s+/).slice(-2).map(name => name[0]).join('').toUpperCase()
  const connection = useConnection()
  const [collapsed, setCollapsed] = useState(() => readLocal('lecturer-agent-collapsed') === 'true')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [panel, setPanel] = useState<Panel | null>(null)
  const [unreadIds, setUnreadIds] = useState<string[]>(initialUnread)
  const header = useRef<HTMLElement>(null)
  const scrollArea = useRef<HTMLElement>(null)
  const previousPath = useRef(path)
  const unread = unreadIds.length
  const connectionText = {
    checking: 'Checking API and database',
    connected: 'API and database connected',
    unavailable: 'API or database unavailable',
  }[connection]

  useEffect(() => {
    if (path === previousPath.current) return
    previousPath.current = path
    setNotice(current => current?.path === path ? current : null)
    scrollArea.current?.scrollTo(0, 0)
    const focus = requestAnimationFrame(() => document.getElementById('workspace-title')?.focus({ preventScroll: true }))
    return () => cancelAnimationFrame(focus)
  }, [path])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPanel(null)
        setMobileOpen(false)
        setSearchOpen(true)
      }
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [])

  useEffect(() => {
    if (!panel) return
    function outsideClick(event: PointerEvent) {
      if (event.target instanceof Element && !event.target.closest('.topbar-popover') && !event.target.closest('[data-popover-trigger]')) setPanel(null)
    }
    function outsideFocus(event: FocusEvent) {
      if (!(event.target instanceof Element)) return
      if (!event.target.closest(`#popover-${panel}, [data-popover-trigger="${panel}"]`)) setPanel(null)
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      setPanel(null)
      header.current?.querySelector<HTMLElement>(`[data-popover-trigger="${panel}"]`)?.focus()
    }
    document.addEventListener('pointerdown', outsideClick)
    document.addEventListener('focusin', outsideFocus)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outsideClick)
      document.removeEventListener('focusin', outsideFocus)
      document.removeEventListener('keydown', escape)
    }
  }, [panel])

  function toggleSidebar() {
    saveLocal('lecturer-agent-collapsed', String(!collapsed))
    setCollapsed(!collapsed)
  }

  function trigger(name: Panel) {
    return {
      'aria-expanded': panel === name,
      'aria-controls': panel === name ? `popover-${name}` : undefined,
      'data-popover-trigger': name,
      onClick: () => setPanel(panel === name ? null : name),
    }
  }

  function selectCourse(id: string) {
    setSelectedId(id)
    saveLocal(coursePreference, id)
  }

  function changed(message: string, targetPath = path) {
    setNotice({ path: targetPath, message })
    setRevision(current => current + 1)
  }

  async function exit() {
    setExitError('')
    setExitBusy(true)
    try { await signOut(); clearCourseDraft(session.user.id) }
    catch (error) { setExitError(errorMessage(error)) }
    finally { setExitBusy(false) }
  }

  function closePanel() { setPanel(null) }
  function openSearch() { closePanel(); setSearchOpen(true) }

  return (
    <div className={`workspace ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <a href="#workspace-main" className="skip-link">Skip to content</a>
      <aside className="sidebar">
        <WorkspaceLink className="brand" href={overviewPath} aria-label="Lecturer Agent home">
          <span className="brand-mark"><Network size={22} strokeWidth={1.7} /></span>
          <span className="brand-copy"><strong>Lecturer Agent</strong><small>Lecturer workspace</small></span>
        </WorkspaceLink>
        <Navigation path={path} />
        <div className="sidebar-bottom">
          <span className="sidebar-demo"><span /> Lecturer workspace</span>
          <button type="button" className="collapse-button" onClick={toggleSidebar} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}<span>Collapse sidebar</span>
          </button>
        </div>
      </aside>
      <div className="workspace-body">
        <header className="topbar" ref={header}>
          <button type="button" className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => { closePanel(); setMobileOpen(true) }}><Menu /></button>
          <div className="topbar-course">
            <button type="button" className="course-button" {...trigger('course')} aria-label="Switch course">
              <span className="course-icon"><Network size={16} /></span><span>{selectedCourse?.name ?? (directory.state === 'loading' ? 'Loading courses…' : 'Select a course')}</span><ChevronsUpDown size={15} />
            </button>
            {panel === 'course' && <section className="topbar-popover course-popover" id="popover-course" aria-label="Available courses">
              <div className="popover-heading"><strong>Switch course</strong></div>
              <div className="course-picker-list">
                {directory.state === 'loading' && <p role="status">Loading your courses…</p>}
                {directory.state === 'error' && <p role="alert">{directory.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>}
                {directory.state === 'ready' && !activeCourses.length && <p>No active courses.</p>}
                {activeCourses.map(item => <WorkspaceLink key={item.id} className="popover-row" href={path === materialsPath ? materialsFor(item.id) : path === studentsPath ? studentsFor(item.id) : path === missionsPath ? missionsFor(item.id) : path === policiesPath ? policiesFor(item.id) : path === agentPath ? agentFor(item.id) : overviewPath}
                  aria-current={item.id === selectedCourse?.id ? 'true' : undefined}
                  onClick={() => { selectCourse(item.id); closePanel() }}>
                  <BookOpen size={17} /><span><strong>{item.name}</strong><small>{item.code} · {item.semester} · {item.academic_year}</small></span>
                  {item.id === selectedCourse?.id && <Check size={16} />}
                </WorkspaceLink>)}
              </div>
              <WorkspaceLink className="popover-footer" href="/lecturer/courses" onClick={closePanel}>My Courses <ArrowRight size={15} /></WorkspaceLink>
            </section>}
          </div>
          <div className="topbar-tools">
            <button className="search-button" type="button" onClick={openSearch} aria-label="Search workspace">
              <Search size={18} /><span>Search workspace</span><kbd><Command size={12} /> / Ctrl K</kbd>
            </button>
            <div className="topbar-control">
              <button type="button" className="icon-button bell-button" {...trigger('notifications')} aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}>
                <Bell />{unread > 0 && <span className="notification-dot" />}
              </button>
              {panel === 'notifications' && <section className="topbar-popover notification-popover" id="popover-notifications" aria-label="Notification center">
                <div className="popover-heading"><div><strong>Notifications</strong><small>Demo inbox · {unread} unread</small></div>
                  <button type="button" className="plain-button" aria-disabled={!unread} onClick={() => { if (unread) setUnreadIds([]) }}>Mark all read</button>
                </div>
                <ul className="notification-list">{activity.map(item => {
                  const Icon = activityIcons[item.kind]
                  const isUnread = unreadIds.includes(item.id)
                  return <li key={item.id} className={`notification-row ${isUnread ? 'is-unread' : ''}`}>
                    <span className="activity-icon"><Icon size={16} /></span>
                    <span className="row-copy"><strong>{item.title}</strong><small>{item.time}</small></span>
                    <button type="button" className="icon-button notification-action" title={isUnread ? 'Mark as read' : 'Mark as unread'}
                      aria-label={`${isUnread ? 'Mark as read' : 'Mark as unread'}: ${item.title}`}
                      onClick={() => setUnreadIds(current => current.includes(item.id) ? current.filter(id => id !== item.id) : [...current, item.id])}>
                      {isUnread ? <Check size={16} /> : <span className="read-indicator" />}
                    </button>
                  </li>
                })}</ul>
                <WorkspaceLink className="popover-footer" href="/lecturer/notifications" onClick={closePanel}>Notification history <ArrowRight size={15} /></WorkspaceLink>
              </section>}
            </div>
            <div className="topbar-control">
              <button type="button" className="profile-button" {...trigger('profile')} aria-label="Lecturer profile">
                <span className="profile-avatar">{initials}</span><span className="profile-name">{profile}</span><ChevronDown size={14} />
              </button>
              {panel === 'profile' && <section className="topbar-popover profile-popover" id="popover-profile" aria-label="Lecturer profile and appearance">
                <div className="popover-heading"><div><strong>{profile}</strong><small>Lecturer · {session.user.email}</small></div></div>
                <fieldset className="appearance"><legend>Appearance</legend>
                  <div className="segmented">{appearanceOptions.map(option => (
                    <button key={option.value} type="button" aria-pressed={appearance === option.value} onClick={() => setAppearance(option.value)}>
                      <option.icon size={15} />{option.label}
                    </button>
                  ))}</div>
                </fieldset>
                <WorkspaceLink className="popover-footer" href="/lecturer/settings" onClick={closePanel}><Settings size={15} /> Settings <ArrowRight size={15} /></WorkspaceLink>
                <button type="button" className="popover-footer sign-out" disabled={exitBusy} onClick={() => void exit()}><LogOut size={15} /> {exitBusy ? 'Signing out…' : 'Sign out'}</button>
                {exitError && <p className="course-error profile-error" role="alert">{exitError}</p>}
              </section>}
            </div>
          </div>
        </header>
        <main className="workspace-scroll" id="workspace-main" tabIndex={0} ref={scrollArea}>
          <div className="workspace-main">
            {path !== overviewPath && <nav className="breadcrumbs" aria-label="Breadcrumb">
              <WorkspaceLink href={overviewPath}>Lecturer workspace</WorkspaceLink><span aria-hidden="true">/</span><span aria-current="page">{activePage?.label ?? (missionRoute || missionNew ? 'Learning missions' : studentProfile || path === enrollPath ? 'Students' : materialEdit || materialUpload ? 'Learning materials' : courseRoute ? 'Course details' : path === coursesPath + '/archived' ? 'Archived courses' : 'Page unavailable')}</span>
            </nav>}
            {notice?.path === path && <div role="status" className="course-notice course-flash"><span>{notice.message}</span><button type="button" className="icon-button" aria-label="Dismiss message" onClick={() => setNotice(null)}><X size={16} /></button></div>}
            {path === overviewPath ? <Dashboard course={selectedCourse} detail={courseDetail.state === 'ready' ? courseDetail.data : undefined}
              loading={directory.state === 'loading'} error={directory.state === 'error' ? directory.message : ''}
              retry={() => setRevision(current => current + 1)} />
              : path === coursesPath || path === coursesPath + '/archived' ? <CourseIndex key={path} archived={path.endsWith('/archived')} revision={revision} />
              : path === coursesPath + '/new' || courseRoute?.[2] ? <CourseFormPage key={path} courseId={courseRoute?.[1]} userId={session.user.id} csrf={session.csrf_token} onSaved={item => {
                if (!courseRoute) selectCourse(item.id)
                changed(courseRoute ? 'Course changes saved.' : 'Course created.', coursePath(item.id))
                selectRoute(coursePath(item.id))
              }} />
              : path === studentsPath ? <StudentDirectory {...courseProps} />
              : path === enrollPath ? <StudentEnrollment {...courseProps} onEnrolled={item => {
                const target = profilePath(item.id)
                changed('Student enrolled.', target)
                selectRoute(target)
              }} />
              : studentProfile ? <StudentProfile key={studentProfile[1]} id={studentProfile[1]} csrf={session.csrf_token} />
              : path === agentPath ? <CentralAgent {...courseProps} selectedCourseId={selectedCourse?.id} />
              : path === policiesPath ? <AcademicPolicies {...courseProps} selectedCourseId={selectedCourse?.id} />
              : path === missionsPath ? <MissionLibrary {...courseProps} />
              : missionNew || missionRoute?.[2] ? <MissionEditor key={path} {...courseProps} id={missionRoute?.[1]} onSaved={item => {
                const target = missionPath(item.id)
                changed(item.status === 'draft' ? 'Draft saved.' : 'Mission updated.', target)
                selectRoute(target)
              }} />
              : missionRoute ? <MissionPage key={missionRoute[1]} id={missionRoute[1]} csrf={session.csrf_token} />
              : path === materialsPath ? <Materials
                courses={directory.state === 'ready' ? directory.data : []} coursesLoading={directory.state === 'loading'}
                coursesError={directory.state === 'error' ? directory.message : ''} retryCourses={() => setRevision(value => value + 1)} csrf={session.csrf_token} />
              : materialUpload || materialEdit ? <MaterialEditor key={path} id={materialEdit?.[1]}
                courses={directory.state === 'ready' ? directory.data : []} coursesLoading={directory.state === 'loading'}
                coursesError={directory.state === 'error' ? directory.message : ''} retryCourses={() => setRevision(value => value + 1)}
                csrf={session.csrf_token} onSaved={(item, message) => {
                  changed(message, materialsPath)
                  selectRoute(materialsFor(item.course_id, item.topic_id ?? undefined))
                }} />
              : courseRoute ? <CoursePage key={courseRoute[1]} courseId={courseRoute[1]} csrf={session.csrf_token} revision={revision} onChange={changed} onSelect={selectCourse} />
              : <Upcoming path={path} />}
            <footer className="workspace-footer">
              <span>{path === agentPath ? 'Student analytics are unavailable in this workspace.' : 'Learning analytics and AI recommendations are demo data.'}</span>
              <span role="status" className={`connection connection-${connection}`}><span />{connectionText}</span>
            </footer>
          </div>
        </main>
      </div>
      {mobileOpen && <Dialog title="Lecturer Agent" onClose={() => setMobileOpen(false)} className="mobile-drawer">
        <Navigation path={path} onNavigate={() => setMobileOpen(false)} />
      </Dialog>}
      {searchOpen && <SearchDialog onClose={() => setSearchOpen(false)} />}
    </div>
  )
}
