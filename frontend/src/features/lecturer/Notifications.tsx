import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRight, Bell, Check, ChevronLeft, ChevronRight } from 'lucide-react'
import { errorMessage } from '../../app/api'
import type { Course } from './courseApi'
import { selectRoute, WorkspaceLink } from './routes'
import { PageHead } from '../../app/shell/PageHead'
import { Sheet } from '../../app/shell/Sheet'
import { categoryLabels, getNotifications, notificationsPath, type Notice, type NoticePage, writeWorkspace } from './workspaceApi'

const pageSize = 12
const recentQuery = new URLSearchParams({ limit: '5' })
const relativeTime = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })

function elapsed(value: string) {
  const seconds = Math.round((Date.parse(value) - Date.now()) / 1000)
  const minutes = Math.trunc(seconds / 60)
  const hours = Math.trunc(minutes / 60)
  const days = Math.trunc(hours / 24)
  if (days) return relativeTime.format(days, 'day')
  if (hours) return relativeTime.format(hours, 'hour')
  return minutes ? relativeTime.format(minutes, 'minute') : 'Just now'
}

export function useNotifications(csrf: string, sounds: boolean, revision: number) {
  const [recent, setRecent] = useState<NoticePage>()
  const [version, setVersion] = useState(0)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)
  const lastUnread = useRef<number | undefined>(undefined)
  const audio = useRef<AudioContext | null>(null)
  const enabled = useRef(sounds)
  useEffect(() => { enabled.current = sounds }, [sounds])

  useEffect(() => {
    function unlock() {
      if (!enabled.current || !window.AudioContext) return
      try {
        const context = audio.current ?? new AudioContext()
        audio.current = context
        void context.resume().catch(() => undefined)
      } catch { /* Browser audio is optional. */ }
    }
    window.addEventListener('pointerdown', unlock)
    window.addEventListener('keydown', unlock)
    return () => {
      window.removeEventListener('pointerdown', unlock)
      window.removeEventListener('keydown', unlock)
      void audio.current?.close().catch(() => undefined)
      audio.current = null
    }
  }, [])

  const refresh = useCallback(async (reconcile = true) => {
    active.current?.abort()
    const controller = new AbortController()
    active.current = controller
    try {
      if (reconcile) await writeWorkspace('/notifications/refresh', csrf, 'POST', undefined, controller.signal)
      const data = await getNotifications(recentQuery, controller.signal)
      if (controller.signal.aborted) return
      const context = audio.current
      const playSound = reconcile && enabled.current && !document.hidden && context?.state === 'running' &&
        lastUnread.current !== undefined && data.unread > lastUnread.current
      lastUnread.current = data.unread
      setRecent(data)
      setVersion(value => value + 1)
      setError('')
      if (playSound) try {
        const oscillator = context.createOscillator()
        const gain = context.createGain()
        const now = context.currentTime
        oscillator.frequency.value = 587
        gain.gain.setValueAtTime(.055, now)
        gain.gain.exponentialRampToValueAtTime(.001, now + .2)
        oscillator.connect(gain)
        gain.connect(context.destination)
        oscillator.start(now)
        oscillator.stop(now + .2)
      } catch { /* Audio errors leave the inbox usable. */ }
    } catch (cause) {
      if (!controller.signal.aborted) setError(errorMessage(cause))
    }
  }, [csrf])

  useEffect(() => {
    function visibleRefresh() { if (!document.hidden) void refresh() }
    visibleRefresh()
    const interval = window.setInterval(visibleRefresh, 60_000)
    document.addEventListener('visibilitychange', visibleRefresh)
    return () => {
      window.clearInterval(interval)
      document.removeEventListener('visibilitychange', visibleRefresh)
      active.current?.abort()
    }
  }, [refresh, revision])

  async function mark(item?: Notice) {
    setBusy(true)
    setError('')
    try {
      if (item) await writeWorkspace('/notifications/' + item.id + '/read', csrf, 'PATCH')
      else await writeWorkspace('/notifications/read-all', csrf, 'POST', {})
      void refresh(false)
      return true
    } catch (cause) {
      setError(errorMessage(cause))
      return false
    } finally {
      setBusy(false)
    }
  }

  return { recent, error, busy, version, refresh, mark }
}

type Notifications = ReturnType<typeof useNotifications>

function Rows({ items, inbox, close, focusAfterRead }: {
  items: Notice[]; inbox: Notifications; close?: () => void; focusAfterRead?: () => void
}) {
  return <ul className="inbox-rows">{items.map(item => (
    <li className={'inbox-row' + (item.read_at ? '' : ' is-unread')} key={item.id}>
      <WorkspaceLink className="inbox-entry" href={item.href} onClick={event => {
        if (event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return
        if (item.read_at) { close?.(); return }
        event.preventDefault()
        if (inbox.busy) return
        void inbox.mark(item).then(success => {
          if (success) { close?.(); selectRoute(item.href) }
        })
      }}>
        <span className="inbox-dot" aria-hidden="true" />
        <span className="inbox-copy"><strong>{item.title}</strong>
          <small>{item.course_code} · {categoryLabels[item.category]}{item.read_at ? '' : ' · Unread'}</small>
        </span>
        <time dateTime={item.created_at} title={new Date(item.created_at).toLocaleString()}>{elapsed(item.created_at)}</time>
      </WorkspaceLink>
      {!item.read_at && <button className="icon-button inbox-read" type="button" aria-disabled={inbox.busy}
        aria-label={'Mark as read: ' + item.title} title="Mark as read" onClick={event => {
          if (inbox.busy) return
          if (event.detail === 0) {
            if (focusAfterRead) focusAfterRead()
            else event.currentTarget.parentElement?.querySelector('a')?.focus()
          }
          void inbox.mark(item)
        }}><Check size={17} aria-hidden="true" /></button>}
    </li>
  ))}</ul>
}

function MarkAll({ inbox }: { inbox: Notifications }) {
  const count = inbox.recent?.unread ?? 0
  return <button type="button" className="plain-button inbox-mark-all" aria-disabled={!count || inbox.busy}
    onClick={() => { if (count && !inbox.busy) void inbox.mark() }}>Mark all as read</button>
}

function InboxError({ message, retry }: { message: string; retry: () => void }) {
  return <p className="inbox-message course-error" role="alert">{message} <button type="button" className="plain-button" onClick={retry}>Try again</button></p>
}

const emptyContent = {
  inbox: ['No notifications yet', 'Course reminders and updates will appear here.'],
  unread: ['You’re all caught up', 'There are no unread notifications.'],
  filtered: ['No matching notifications', 'Try a different course or category.'],
} as const

function InboxEmpty({ kind, reset }: { kind: keyof typeof emptyContent; reset?: () => void }) {
  const [title, detail] = emptyContent[kind]
  return <div className="inbox-empty">
    <Bell size={21} aria-hidden="true" />
    <div role="status"><h2>{title}</h2><p>{detail}</p></div>
    {reset && <button type="button" className="plain-button" onClick={reset}>Clear filters</button>}
  </div>
}

export function NotificationPopover({ inbox, close }: { inbox: Notifications; close: () => void }) {
  return <section className="topbar-popover notification-popover inbox-popover" id="popover-notifications" aria-label="Notification center">
    <div className="popover-heading"><strong>Notifications</strong><MarkAll inbox={inbox} /></div>
    {inbox.error && <InboxError message={inbox.error} retry={() => void inbox.refresh()} />}
    {inbox.recent ? (inbox.recent.items.length ? <Rows items={inbox.recent.items} inbox={inbox} close={close} />
      : <InboxEmpty kind="inbox" />)
      : !inbox.error && <p className="inbox-message" role="status">Loading notifications…</p>}
    <WorkspaceLink className="popover-footer" href={notificationsPath} onClick={close}>View all notifications <ArrowRight size={15} /></WorkspaceLink>
  </section>
}

export function NotificationHistory({ inbox, courses }: { inbox: Notifications; courses: Course[] }) {
  const [unread, setUnread] = useState(false)
  const [course, setCourse] = useState('')
  const [category, setCategory] = useState('')
  const [page, setPage] = useState(0)
  const [data, setData] = useState<NoticePage>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const filterKey = [unread, course, category, page].join('/')
  const [loadedKey, setLoadedKey] = useState('')
  const unreadControl = useRef<HTMLButtonElement>(null)
  const categoryControl = useRef<HTMLSelectElement>(null)
  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ limit: String(pageSize), offset: String(pageSize * page), unread: String(unread) })
    if (course) query.set('course_id', course)
    if (category) query.set('category', category)
    setError('')
    getNotifications(query, controller.signal).then(result => {
      if (controller.signal.aborted) return
      if (page && page * pageSize >= result.total) { setPage(Math.max(0, Math.ceil(result.total / pageSize) - 1)); return }
      setData(result)
      setLoadedKey(filterKey)
    }).catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
    return () => controller.abort()
  }, [attempt, category, course, filterKey, inbox.version, page, unread])

  const current = loadedKey === filterKey ? data : undefined
  const pages = Math.ceil((current?.total ?? 0) / pageSize)
  const filtered = Boolean(course || category)
  const emptyKind = inbox.recent?.total === 0 ? 'inbox' : filtered ? 'filtered' : unread ? 'unread' : 'inbox'

  function clearFilters() {
    setCourse('')
    setCategory('')
    setPage(0)
    categoryControl.current?.focus()
  }
  return <>
    <PageHead title="Notifications" detail="Course reminders and updates that need your attention." />
    <Sheet title="Inbox" actions={<MarkAll inbox={inbox} />} aside={<div className="sheet-controls inbox-toolbar">
      <div role="group" aria-label="Read status" className="segmented account-choice inbox-status">
        <button type="button" aria-pressed={!unread} onClick={() => { setUnread(false); setPage(0) }}>All</button>
        <button ref={unreadControl} type="button" aria-pressed={unread} onClick={() => { setUnread(true); setPage(0) }}>Unread</button>
      </div>
      <label className="course-field" htmlFor="notification-category"><span>Category</span><select ref={categoryControl} id="notification-category" aria-label="Category" value={category} onChange={event => { setCategory(event.target.value); setPage(0) }}>
        <option value="">All categories</option>{Object.entries(categoryLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label className="course-field" htmlFor="notification-course"><span>Course</span><select id="notification-course" aria-label="Course" value={course} onChange={event => { setCourse(event.target.value); setPage(0) }}>
        <option value="">All courses</option>{courses.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
      </select></label>
    </div>}>
      {error && <InboxError message={error} retry={() => setAttempt(value => value + 1)} />}
      {inbox.error && <InboxError message={inbox.error} retry={() => void inbox.refresh()} />}
      <div className="inbox-history">
        {current?.items.length ? <Rows items={current.items} inbox={inbox}
          focusAfterRead={unread ? () => unreadControl.current?.focus() : undefined} />
          : !error && (current
            ? <InboxEmpty kind={emptyKind} reset={emptyKind === 'filtered' ? clearFilters : undefined} />
            : <p className="inbox-message" role="status">Loading notifications…</p>)}
      </div>
      {pages > 1 && <nav className="inbox-pages" aria-label="Notification pages">
        <button type="button" className="icon-button" aria-label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft /></button>
        <span aria-live="polite">Page {page + 1} of {pages}</span>
        <button type="button" className="icon-button" aria-label="Next page" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}><ChevronRight /></button>
      </nav>}
    </Sheet>
  </>
}
