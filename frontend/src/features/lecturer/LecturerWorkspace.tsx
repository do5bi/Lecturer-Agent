import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import {
  ArrowLeft, ArrowRight, Bell, Check, ChevronDown, ChevronsUpDown, CircleHelp, Command,
  Menu, Monitor, Moon, Network, PanelLeftClose, PanelLeftOpen, Search, Settings, Sun,
} from 'lucide-react'
import { activityIcons, Dashboard } from './Dashboard'
import { activity, course } from './demo'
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
  const resultList = useRef<HTMLUListElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const results = words.length
    ? destinations.filter(destination => {
      const searchable = `${destination.label} ${destination.description ?? ''}`.toLowerCase().replace(/\bpolicies\b/g, 'policies policy')
      return words.every(word => searchable.includes(word))
    })
    : destinations.slice(0, 5)
  function submit(event: FormEvent) {
    event.preventDefault()
    if (!results.length) return
    onClose()
    selectRoute(results[0].href)
  }
  function moveResultFocus(event: ReactKeyboardEvent<HTMLFormElement>) {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const links = [...(resultList.current?.querySelectorAll('a') ?? [])]
    if (!links.length) return
    const current = links.indexOf(document.activeElement as HTMLAnchorElement)
    const next = event.key === 'ArrowDown' ? (current + 1) % links.length : current - 1
    event.preventDefault()
    if (next < 0) searchInput.current?.focus()
    else links[next].focus()
  }

  return <Dialog title="Search workspace" onClose={onClose}>
    <form onSubmit={submit} onKeyDown={moveResultFocus}>
      <label className="search-input"><Search size={19} /><input ref={searchInput} data-initial-focus type="search" aria-label="Search destinations" placeholder="Find a page or action…" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <p className="search-count" aria-live="polite">{words.length ? (results.length ? `${results.length} ${results.length === 1 ? 'matching destination' : 'matching destinations'}` : 'No destinations match.') : 'Suggested destinations'}</p>
      <ul className="search-list" ref={resultList}>{results.map(result => <li key={result.href}>
        <WorkspaceLink href={result.href} onClick={onClose}><result.icon size={17} /><span>{result.label}</span><ArrowRight size={15} /></WorkspaceLink>
      </li>)}</ul>
      <button hidden type="submit">Go to first result</button>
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

export function LecturerWorkspace() {
  const path = useWorkspacePath()
  const activePage = destinations.find(destination => destination.href === path)
  const [appearance, setAppearance] = useAppearance()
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
          <span className="sidebar-demo"><span /> Demo workspace</span>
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
              <span className="course-icon"><Network size={16} /></span><span>{course.title}</span><ChevronsUpDown size={15} />
            </button>
            {panel === 'course' && <section className="topbar-popover course-popover" id="popover-course" aria-label="Available courses">
              <div className="popover-heading"><strong>Current course</strong></div>
              <WorkspaceLink className="popover-row" href={overviewPath} onClick={closePanel}><Network size={17} /><span><strong>{course.title}</strong><small>{course.code} · Demo course</small></span><Check size={16} /></WorkspaceLink>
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
                <span className="profile-avatar">LH</span><span className="profile-name">Dr. Lina Hassan</span><ChevronDown size={14} />
              </button>
              {panel === 'profile' && <section className="topbar-popover profile-popover" id="popover-profile" aria-label="Lecturer profile and appearance">
                <div className="popover-heading"><div><strong>Dr. Lina Hassan</strong><small>Fictional lecturer</small></div></div>
                <fieldset className="appearance"><legend>Appearance</legend>
                  <div className="segmented">{appearanceOptions.map(option => (
                    <button key={option.value} type="button" aria-pressed={appearance === option.value} onClick={() => setAppearance(option.value)}>
                      <option.icon size={15} />{option.label}
                    </button>
                  ))}</div>
                </fieldset>
                <WorkspaceLink className="popover-footer" href="/lecturer/settings" onClick={closePanel}><Settings size={15} /> Settings <ArrowRight size={15} /></WorkspaceLink>
              </section>}
            </div>
          </div>
        </header>
        <main className="workspace-scroll" id="workspace-main" tabIndex={0} ref={scrollArea}>
          <div className="workspace-main">
            {path !== overviewPath && <nav className="breadcrumbs" aria-label="Breadcrumb">
              <WorkspaceLink href={overviewPath}>Lecturer workspace</WorkspaceLink><span aria-hidden="true">/</span><span aria-current="page">{activePage?.label ?? 'Page unavailable'}</span>
            </nav>}
            {path === overviewPath ? <Dashboard /> : <Upcoming path={path} />}
            <footer className="workspace-footer">
              <span>Demo course data · Fictional learner records</span>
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
