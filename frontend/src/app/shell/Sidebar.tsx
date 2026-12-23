import { useCallback, useEffect, useId, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from 'react'
import { Menu, Network, X, type LucideIcon } from 'lucide-react'
import { WorkspaceLink } from '../../features/lecturer/routes'
import './shell.css'

export type SidebarItem = { href: string; label: string; icon: LucideIcon; active: boolean }
export type SidebarGroup = { label: string; items: SidebarItem[] }

export type SidebarState = {
  id: string
  /** Opened by Ctrl+B or by the Menu button of small screens. */
  opened: boolean
  button: RefObject<HTMLButtonElement | null>
  bar: RefObject<HTMLElement | null>
  open: () => void
  close: () => void
  /** Closes the sidebar and gives the focus back to where it was, if it was in the sidebar. */
  dismiss: () => void
}

export function useSidebar(path: string): SidebarState {
  const id = useId()
  const [opened, setOpened] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const bar = useRef<HTMLElement>(null)
  const returnTo = useRef<HTMLElement | null>(null)
  const open = useCallback(() => {
    returnTo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setOpened(true)
  }, [])
  const close = useCallback(() => setOpened(false), [])
  const dismiss = useCallback(() => {
    if (bar.current?.contains(document.activeElement)) {
      const target = returnTo.current
      if (target?.isConnected && target !== document.body) target.focus()
      else (document.activeElement as HTMLElement).blur()
    }
    setOpened(false)
  }, [])

  useEffect(() => { setOpened(false) }, [path])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'b') return
      if (document.querySelector('dialog[open]')) return
      event.preventDefault()
      if (opened) dismiss()
      else open()
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [opened, open, dismiss])

  useEffect(() => {
    if (!opened) return
    const inside = (target: EventTarget | null) => target instanceof Element
      && Boolean(bar.current?.contains(target) || button.current?.contains(target))
    const frame = requestAnimationFrame(() =>
      (bar.current?.querySelector<HTMLElement>('[aria-current="page"]') ?? bar.current?.querySelector('a'))?.focus())
    function outside(event: Event) { if (!inside(event.target)) setOpened(false) }
    function escape(event: KeyboardEvent) { if (event.key === 'Escape' && !event.defaultPrevented) dismiss() }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('focusin', outside)
    document.addEventListener('keydown', escape)
    return () => {
      cancelAnimationFrame(frame)
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('focusin', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [opened, dismiss])

  return { id, opened, button, bar, open, close, dismiss }
}

/** Small screens have no room for the icons, so this button brings the sidebar in from the side. */
export function SidebarButton({ sidebar }: { sidebar: SidebarState }) {
  const { opened } = sidebar
  return <button ref={sidebar.button} type="button" className="sidebar-button"
    aria-label={opened ? 'Close navigation menu' : 'Open navigation menu'} aria-expanded={opened} aria-controls={sidebar.id}
    onClick={() => { if (opened) sidebar.dismiss(); else sidebar.open() }}>
    {opened ? <X size={19} aria-hidden="true" /> : <Menu size={19} aria-hidden="true" />}
  </button>
}

/** Only the icons stay at the side of the page. The pointer or the keyboard focus opens the names beside them. */
export function Sidebar({ sidebar, label, home, groups }: { sidebar: SidebarState; label: string; home: string; groups: SidebarGroup[] }) {
  const { opened, bar, close, dismiss } = sidebar
  // Only a mouse opens the sidebar by coming near, and only where the icons are always there. A tap goes straight to its page.
  const [hovered, setHovered] = useState(false)

  function move(event: ReactKeyboardEvent<HTMLElement>) {
    const links = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('.sidebar-link'))
    const at = links.indexOf(document.activeElement as HTMLElement)
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? links.length - 1
      : event.key === 'ArrowDown' ? (at + 1) % links.length
      : event.key === 'ArrowUp' ? (at <= 0 ? links.length : at) - 1 : -1
    if (next < 0) return
    event.preventDefault()
    links[next].focus()
  }

  let index = 0
  return <>
    <div className="sidebar-scrim" data-open={opened ? '' : undefined} aria-hidden="true" />
    <nav ref={bar} id={sidebar.id} className="sidebar" aria-label={label} data-open={opened || hovered ? '' : undefined} onKeyDown={move}
      onPointerEnter={event => { if (event.pointerType === 'mouse' && window.matchMedia('(min-width: 821px)').matches) setHovered(true) }} onPointerLeave={() => setHovered(false)}>
      <WorkspaceLink href={home} className="sidebar-brand" aria-label="Cassandra home" onClick={close}>
        <span className="brand-mark"><Network size={20} strokeWidth={1.7} aria-hidden="true" /></span><strong className="sidebar-label">Cassandra</strong>
      </WorkspaceLink>
      {groups.map(group => <div className="sidebar-group" role="group" aria-label={group.label} key={group.label}>
        <p aria-hidden="true"><span className="sidebar-label">{group.label}</span></p>
        {group.items.map(item => <WorkspaceLink key={item.href} href={item.href} className="sidebar-link" style={{ '--i': index++ } as CSSProperties}
          aria-current={item.active ? 'page' : undefined} onClick={item.active ? dismiss : close}>
          <item.icon size={20} strokeWidth={1.9} aria-hidden="true" /><span className="sidebar-label">{item.label}</span>
        </WorkspaceLink>)}
      </div>)}
    </nav>
  </>
}
