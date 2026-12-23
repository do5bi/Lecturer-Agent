import { useEffect, useRef, useState } from 'react'
import { BookOpen, ChartNoAxesCombined, ChevronDown, LayoutGrid, LogOut, Menu, Network, X } from 'lucide-react'
import { errorMessage } from '../../app/api'
import type { BrowserSession } from '../../app/session'
import { useWorkspacePath, WorkspaceLink } from '../lecturer/routes'
import { useAppearance } from '../lecturer/useLecturerSettings'
import { AppearanceOptions } from '../lecturer/LecturerSettings'
import type { Appearance } from '../lecturer/workspaceApi'
import { coursePath, type Course, type CourseDetail, type Mission, type MissionDetail } from './api'
import { CourseLearning, Courses, MissionActivity, MissionList, PageTitle, Panel, ResourcePage, StudentDashboard } from './StudentPages'
import { ProgressIndex, StudentPractice, StudentProgress } from './StudentPractice'
import { StudentAgent } from './StudentAgent'
import { AssistantLauncher } from '../../app/shell/AssistantLauncher'
import { SectionRail } from '../../app/shell/SectionRail'
import { switchAppearance, ThemeToggle } from '../../app/shell/ThemeToggle'
import { StudentQuickChat } from './QuickChat'
import './student.css'

const appearanceKey = 'cassandra-student-appearance'

function rememberAppearance(value: Appearance) {
  try { localStorage.setItem(appearanceKey, value) } catch { /* The choice applies to this visit only. */ }
}

const navigation = [
  { href: '/student', label: 'Overview', icon: LayoutGrid },
  { href: '/student/courses', label: 'My courses', icon: BookOpen },
  { href: '/student/progress', label: 'Learning progress', icon: ChartNoAxesCombined },
]

const tabs = [
  { path: '', label: 'Learn' }, { path: '/missions', label: 'Missions' }, { path: '/practice', label: 'Practice' },
  { path: '/agent', label: 'Personal Agent' }, { path: '/plan', label: 'Learning plan' },
  { path: '/progress', label: 'Progress' }, { path: '/privacy', label: 'Memory and privacy' },
]

function Navigation({ path, onNavigate }: { path: string; onNavigate?: () => void }) {
  return <nav className="sidebar-nav" aria-label="Student workspace"><div className="nav-group">
    {navigation.map(({ href, label, icon: Icon }) => {
      const active = path === href || (href !== '/student' && path.startsWith(href + '/'))
      return <WorkspaceLink key={href} href={href} className={'nav-link' + (active ? ' is-active' : '')}
        aria-current={active ? 'page' : undefined} onClick={onNavigate}><Icon size={18} aria-hidden="true" /><span>{label}</span></WorkspaceLink>
    })}
  </div></nav>
}

function CourseWorkspace({ course, view, csrf }: { course: CourseDetail; view: string; csrf: string }) {
  const base = coursePath(course.id)
  const mission = /^\/missions\/([\da-f-]{36})$/.exec(view)
  if (!mission && !tabs.some(tab => tab.path === view)) return <PageTitle title="Page unavailable" />
  const active = mission ? '/missions' : view
  return <>
    <WorkspaceLink href="/student/courses" className="course-back">My courses</WorkspaceLink>
    {!mission && <PageTitle title={course.name} detail={course.code + ' · ' + course.semester + ' · ' + course.academic_year} />}
    <nav className="student-course-nav" aria-label="Course sections">
      {tabs.map(tab => <WorkspaceLink key={tab.path} href={base + tab.path}
        aria-current={active === tab.path ? 'page' : undefined}>{tab.label}</WorkspaceLink>)}
    </nav>
    {mission ? <ResourcePage<MissionDetail> path={base + view}>{item => <MissionActivity key={item.id} initial={item} csrf={csrf} />}</ResourcePage>
      : view === '' ? <CourseLearning course={course} />
      : view === '/missions' ? <Panel title="Course missions"><ResourcePage<Mission[]> path={base + '/missions'}>{items => <MissionList items={items} />}</ResourcePage></Panel>
      : view === '/practice' ? <StudentPractice courseId={course.id} csrf={csrf} />
      : view === '/progress' ? <StudentProgress courseId={course.id} />
      : <StudentAgent course={course} csrf={csrf} view={view === '/plan' ? 'plan' : view === '/privacy' ? 'privacy' : 'agent'} />}
  </>
}

export function StudentWorkspace({ session, signOut }: { session: BrowserSession; signOut: () => Promise<void> }) {
  const path = useWorkspacePath()
  const [appearance, setAppearance] = useState<Appearance>(() => {
    try {
      const saved = localStorage.getItem(appearanceKey)
      return saved === 'light' || saved === 'dark' ? saved : 'system'
    } catch { return 'system' }
  })
  const [error, setError] = useState('')
  const [signingOut, setSigningOut] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const profileControl = useRef<HTMLDivElement>(null)
  const profileButton = useRef<HTMLButtonElement>(null)
  const initials = session.user.display_name.trim().split(/\s+/).slice(-2).map(name => name[0]).join('').toUpperCase()
  const scroll = useRef<HTMLElement>(null)
  const drawer = useRef<HTMLDialogElement>(null)
  const lastPath = useRef(path)
  const route = /^\/student\/courses\/([\da-f-]{36})(.*)$/.exec(path)
  useAppearance(appearance)
  function chooseAppearance(value: Appearance) {
    rememberAppearance(value)
    setAppearance(value)
  }

  useEffect(() => {
    if (!profileOpen) return
    function closeOutside(event: PointerEvent) {
      if (event.target instanceof Node && !profileControl.current?.contains(event.target)) setProfileOpen(false)
    }
    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [profileOpen])

  useEffect(() => {
    if (lastPath.current === path) return
    lastPath.current = path
    scroll.current?.scrollTo(0, 0)
    scroll.current?.focus({ preventScroll: true })
  }, [path])

  async function exit() {
    setError('')
    setSigningOut(true)
    try { await signOut() }
    catch (failure) { setError(errorMessage(failure)); setSigningOut(false) }
  }

  return <div className="workspace student-workspace">
    <a className="skip-link" href="#student-main" onClick={event => {
      event.preventDefault()
      scroll.current?.focus()
    }}>Skip to content</a>
    <aside className="sidebar">
      <WorkspaceLink href="/student" className="brand"><span className="brand-mark"><Network size={21} aria-hidden="true" /></span>
        <span className="brand-copy"><strong>Cassandra</strong><small>Student workspace</small></span></WorkspaceLink>
      <Navigation path={path} />
    </aside>
    <div className="workspace-body">
      <header className="topbar student-topbar">
        <button className="icon-button mobile-menu" type="button" aria-label="Open student navigation"
          onClick={() => drawer.current?.showModal()}><Menu aria-hidden="true" /></button>
        <strong className="student-header-name">Student workspace</strong>
        <div className="topbar-tools">
          <ThemeToggle onChange={chooseAppearance} />
          <div className="topbar-control" ref={profileControl} onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget)) setProfileOpen(false)
          }} onKeyDown={event => {
            if (event.key === 'Escape' && profileOpen) {
              setProfileOpen(false)
              profileButton.current?.focus()
            }
          }}>
            <button className="profile-button" type="button" ref={profileButton} aria-label="Student profile"
              aria-expanded={profileOpen} aria-controls={profileOpen ? 'student-profile' : undefined}
              onClick={() => setProfileOpen(open => !open)}>
              <span className="profile-avatar">{initials}</span><span className="profile-name">{session.user.display_name}</span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>
            {profileOpen && <section className="topbar-popover profile-popover" id="student-profile" aria-label="Student profile and appearance">
              <div className="popover-heading"><div><strong>{session.user.display_name}</strong><small>Student · {session.user.email}</small></div></div>
              <fieldset className="appearance"><legend>Appearance</legend>
                <AppearanceOptions value={appearance} disabled={false} onChange={(value, origin) => switchAppearance(value, origin, chooseAppearance)} />
              </fieldset>
              <button className="popover-footer sign-out" type="button" disabled={signingOut} onClick={() => void exit()}>
                <LogOut size={15} aria-hidden="true" />{signingOut ? 'Signing out…' : 'Sign out'}
              </button>
            </section>}
          </div>
        </div>
      </header>
      <main ref={scroll} className="workspace-scroll" id="student-main" tabIndex={-1} aria-label="Student content">
        <div className="workspace-main student-main">
          {error && <p className="course-error" role="alert">{error}</p>}
          {path === '/student' || !path.startsWith('/student') ? <StudentDashboard name={session.user.display_name} />
            : path === '/student/courses' ? <><PageTitle title="My courses" /><Panel title="Enrolled courses">
              <ResourcePage<Course[]> path="/student/courses">{courses => <Courses courses={courses} />}</ResourcePage>
            </Panel></>
            : path === '/student/progress' ? <ProgressIndex />
            : route ? <ResourcePage<CourseDetail> key={route[1]} path={coursePath(route[1])}>{course => <CourseWorkspace key={path} course={course} view={route[2]} csrf={session.csrf_token} />}</ResourcePage>
            : <PageTitle title="Page unavailable" />}
        </div>
      </main>
      <SectionRail scroller={scroll} path={path} />
    </div>
    <AssistantLauncher subtitle="Personal Agent" teaser="Hi! Need help with a topic?">
      <StudentQuickChat courseId={route?.[1]} csrf={session.csrf_token} />
    </AssistantLauncher>
    <dialog ref={drawer} className="dialog mobile-drawer" aria-labelledby="student-menu-title">
      <div className="dialog-inner"><div className="dialog-heading"><h2 id="student-menu-title">Student workspace</h2>
        <button className="icon-button" type="button" aria-label="Close navigation" onClick={() => drawer.current?.close()}><X aria-hidden="true" /></button>
      </div><Navigation path={path} onNavigate={() => drawer.current?.close()} /></div>
    </dialog>
  </div>
}
