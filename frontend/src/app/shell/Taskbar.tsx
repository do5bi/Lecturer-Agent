import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from 'react'
import { Menu, X, type LucideIcon } from 'lucide-react'
import { WorkspaceLink } from '../../features/lecturer/routes'
import './shell.css'

export type TaskbarItem = { href: string; label: string; icon: LucideIcon; active: boolean }
export type TaskbarGroup = { label: string; items: TaskbarItem[] }

/** "command" comes from the Menu button or Ctrl+B and stays open. "edge" follows the pointer at the bottom edge. */
type Opened = 'command' | 'edge'

export type TaskbarState = {
  id: string
  opened: Opened | null
  button: RefObject<HTMLButtonElement | null>
  bar: RefObject<HTMLElement | null>
  open: (how: Opened) => void
  close: () => void
  /** Closes the bar and gives the focus back to the Menu button, if the focus was in the bar. */
  dismiss: () => void
}

const EDGE_DELAY = 140
const LEAVE_DELAY = 450
const UNUSED_DELAY = 1500

/** The navigation stays hidden until it is asked for. It closes on a choice, Escape, a click elsewhere or Ctrl+B. */
export function useTaskbar(path: string): TaskbarState {
  const id = useId()
  const [opened, setOpened] = useState<Opened | null>(null)
  const button = useRef<HTMLButtonElement>(null)
  const bar = useRef<HTMLElement>(null)
  const close = useCallback(() => setOpened(null), [])
  const dismiss = useCallback(() => {
    if (bar.current?.contains(document.activeElement)) button.current?.focus()
    setOpened(null)
  }, [])

  useEffect(() => { setOpened(null) }, [path])

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey || event.key.toLowerCase() !== 'b') return
      if (document.querySelector('dialog[open]')) return
      event.preventDefault()
      if (opened) dismiss()
      else setOpened('command')
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [opened, dismiss])

  useEffect(() => {
    if (!opened) return
    const inside = (target: EventTarget | null) => target instanceof Element
      && Boolean(bar.current?.contains(target) || button.current?.contains(target) || target.closest('.taskbar-edge'))
    const frame = opened === 'command'
      ? requestAnimationFrame(() => (bar.current?.querySelector<HTMLElement>('[aria-current="page"]') ?? bar.current?.querySelector('a'))?.focus())
      : 0
    function outside(event: Event) { if (!inside(event.target)) setOpened(null) }
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape' && !event.defaultPrevented) dismiss()
    }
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

  return { id, opened, button, bar, open: setOpened, close, dismiss }
}

export function TaskbarButton({ taskbar }: { taskbar: TaskbarState }) {
  const open = taskbar.opened !== null
  return <button ref={taskbar.button} type="button" className="taskbar-button" title="Menu (Ctrl+B)"
    aria-label={open ? 'Close navigation menu' : 'Open navigation menu'} aria-expanded={open} aria-controls={taskbar.id}
    onClick={() => { if (open) taskbar.dismiss(); else taskbar.open('command') }}>
    <span className="taskbar-button-icon" data-hidden={open ? '' : undefined}><Menu size={18} aria-hidden="true" /></span>
    <span className="taskbar-button-icon" data-hidden={open ? undefined : ''}><X size={18} aria-hidden="true" /></span>
    <span className="taskbar-button-text">Menu</span>
  </button>
}

export function Taskbar({ taskbar, label, groups }: { taskbar: TaskbarState; label: string; groups: TaskbarGroup[] }) {
  const { opened, bar, open, close } = taskbar
  const timer = useRef(0)
  const later = (action: () => void, delay: number) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(action, delay) }
  useEffect(() => () => window.clearTimeout(timer.current), [])

  function move(event: ReactKeyboardEvent<HTMLElement>) {
    const links = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('a'))
    const at = links.indexOf(document.activeElement as HTMLElement)
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? links.length - 1
      : event.key === 'ArrowRight' || event.key === 'ArrowDown' ? (at + 1) % links.length
      : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? (at - 1 + links.length) % links.length : -1
    if (next < 0) return
    event.preventDefault()
    links[next].focus()
  }

  let index = 0
  return <>
    {/* A shortcut for the pointer only. The Menu button and Ctrl+B do the same for the keyboard and for screen readers. */}
    <div className="taskbar-edge" aria-hidden="true" hidden={opened !== null} onClick={() => open('command')}
      onPointerEnter={event => { if (event.pointerType === 'mouse') later(() => { open('edge'); later(close, UNUSED_DELAY) }, EDGE_DELAY) }}
      onPointerLeave={() => { if (!opened) window.clearTimeout(timer.current) }}><span /></div>
    <div className="taskbar-scrim" data-open={opened ? '' : undefined} aria-hidden="true" />
    <nav ref={bar} id={taskbar.id} className="taskbar" aria-label={label} data-open={opened ? '' : undefined} inert={!opened} onKeyDown={move}
      onPointerEnter={() => window.clearTimeout(timer.current)}
      onPointerLeave={() => { if (opened === 'edge' && !bar.current?.contains(document.activeElement)) later(close, LEAVE_DELAY) }}>
      {groups.map(group => <div className="taskbar-group" role="group" aria-label={group.label} key={group.label}>
        <p aria-hidden="true">{group.label}</p>
        <div className="taskbar-items">
          {group.items.map(item => <WorkspaceLink key={item.href} href={item.href} className="taskbar-link" style={{ '--i': index++ } as React.CSSProperties}
            aria-current={item.active ? 'page' : undefined} onClick={item.active ? taskbar.dismiss : close}>
            <span className="taskbar-icon"><item.icon size={21} strokeWidth={1.9} aria-hidden="true" /></span><span className="taskbar-label">{item.label}</span>
          </WorkspaceLink>)}
        </div>
      </div>)}
    </nav>
  </>
}
