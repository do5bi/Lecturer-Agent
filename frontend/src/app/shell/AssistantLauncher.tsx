import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { MessageCircle, Sparkles, X } from 'lucide-react'
import './shell.css'

const TEASER_KEY = 'cassandra-assistant-teaser-closed'

function teaserClosed() {
  try { return sessionStorage.getItem(TEASER_KEY) === 'true' } catch { return false }
}

/**
 * The round chat button shown on every workspace page, and the panel it opens.
 * The panel's content (which agent it talks to) comes from the workspace.
 */
export function AssistantLauncher({ subtitle, teaser, children }: { subtitle: string; teaser: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [showTeaser, setShowTeaser] = useState(false)
  // Keep the conversation after the panel closes, once it has been opened.
  const [started, setStarted] = useState(false)
  const launcher = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLElement>(null)
  const titleId = useId()
  const panelId = useId()

  // The greeting shows once a visit and leaves by itself, so it does not stand over the page.
  useEffect(() => {
    if (teaserClosed()) return
    const show = window.setTimeout(() => setShowTeaser(true), 1400)
    const hide = window.setTimeout(closeTeaser, 9400)
    return () => { window.clearTimeout(show); window.clearTimeout(hide) }
  }, [])

  useEffect(() => {
    if (!open) return
    const focus = requestAnimationFrame(() => (panel.current?.querySelector<HTMLElement>('textarea:not(:disabled)')
      ?? panel.current?.querySelector<HTMLElement>('select, button:not([data-panel-close])'))?.focus())
    function escape(event: KeyboardEvent) {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      if (document.querySelector('dialog[open]')) return
      setOpen(false)
      launcher.current?.focus()
    }
    document.addEventListener('keydown', escape)
    return () => { cancelAnimationFrame(focus); document.removeEventListener('keydown', escape) }
  }, [open])

  function closeTeaser() {
    setShowTeaser(false)
    try { sessionStorage.setItem(TEASER_KEY, 'true') } catch { /* The teaser simply shows again next time. */ }
  }

  function toggle() {
    closeTeaser()
    setStarted(true)
    setOpen(value => !value)
  }

  return <div className="assistant-dock">
    <section ref={panel} id={panelId} className="assistant-panel" role="dialog" aria-modal="false" aria-labelledby={titleId}
      hidden={!open} data-open={open ? '' : undefined}>
      <header className="assistant-head">
        <span className="assistant-mark" aria-hidden="true"><Sparkles size={20} /></span>
        <div><h2 id={titleId}>Cassandra</h2><p>{subtitle}</p></div>
        <button type="button" className="icon-button" data-panel-close aria-label="Close chat" onClick={() => { setOpen(false); launcher.current?.focus() }}>
          <X size={18} aria-hidden="true" />
        </button>
      </header>
      {started && children}
    </section>
    {showTeaser && !open && <div className="assistant-teaser" role="status">
      <button type="button" className="assistant-teaser-text" onClick={toggle}>{teaser}</button>
      <button type="button" className="assistant-teaser-close" aria-label="Hide this message" onClick={closeTeaser}><X size={15} aria-hidden="true" /></button>
    </div>}
    <button ref={launcher} type="button" className="assistant-launcher" aria-expanded={open} aria-controls={panelId}
      aria-label={open ? 'Close chat' : 'Open chat with Cassandra'} onClick={toggle}>
      <span className="assistant-launcher-icon" data-hidden={open ? '' : undefined}><MessageCircle size={26} strokeWidth={1.75} aria-hidden="true" /></span>
      <span className="assistant-launcher-icon" data-hidden={open ? undefined : ''}><X size={26} strokeWidth={1.75} aria-hidden="true" /></span>
    </button>
  </div>
}

export function TypingDots() {
  return <span className="typing" role="status" aria-label="Cassandra is writing a reply"><span /><span /><span /></span>
}
