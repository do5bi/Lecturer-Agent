import { useEffect, useRef, useState, type RefObject } from 'react'
import './shell.css'

type Section = { label: string; heading: HTMLElement }

const MAX_SECTIONS = 12
// Headings inside these parts of the page are not page sections.
const EXCLUDED = 'dialog, [role="dialog"], .topbar-popover, .assistant-panel, .agent-thread, .student-turns, [hidden]'

function findSections(scroller: HTMLElement): Section[] {
  return Array.from(scroller.querySelectorAll<HTMLElement>('.workspace-main h2'))
    .filter(heading => !heading.closest(EXCLUDED) && heading.getClientRects().length > 0 && heading.textContent?.trim())
    .slice(0, MAX_SECTIONS)
    .map(heading => ({ heading, label: heading.textContent!.trim().replace(/\s+/g, ' ') }))
}

const same = (a: Section[], b: Section[]) => a.length === b.length && a.every((item, index) => item.heading === b[index].heading && item.label === b[index].label)

/**
 * A numbered list of the sections on the current page, fixed beside the content.
 * It reads the page's own h2 headings, so every page gets it without changes.
 */
export function SectionRail({ scroller, path }: { scroller: RefObject<HTMLElement | null>; path: string }) {
  const [sections, setSections] = useState<Section[]>([])
  const [active, setActive] = useState(0)
  const progress = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    const area = scroller.current
    if (!area) return
    let frame = 0
    const refresh = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setSections(current => {
        const found = findSections(area)
        return same(current, found) ? current : found
      }))
    }
    refresh()
    const observer = new MutationObserver(refresh)
    observer.observe(area, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['hidden', 'open'] })
    window.addEventListener('resize', refresh)
    return () => { cancelAnimationFrame(frame); observer.disconnect(); window.removeEventListener('resize', refresh) }
  }, [scroller, path])

  useEffect(() => {
    const area = scroller.current
    if (!area) return
    area.toggleAttribute('data-section-rail', sections.length > 1)
    if (sections.length < 2) return
    let frame = 0
    const track = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const range = area.scrollHeight - area.clientHeight
        const ratio = range > 0 ? Math.min(1, Math.max(0, area.scrollTop / range)) : 1
        if (progress.current) progress.current.style.transform = `scaleY(${ratio})`
        const line = area.getBoundingClientRect().top + area.clientHeight * 0.3
        let current = 0
        sections.forEach((section, index) => { if (section.heading.getBoundingClientRect().top <= line) current = index })
        if (range > 0 && area.scrollTop >= range - 2) current = sections.length - 1
        setActive(current)
      })
    }
    track()
    area.addEventListener('scroll', track, { passive: true })
    return () => { cancelAnimationFrame(frame); area.removeEventListener('scroll', track); area.removeAttribute('data-section-rail') }
  }, [scroller, sections])

  if (sections.length < 2) return null

  function go(index: number) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    sections[index].heading.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
    setActive(index)
  }

  return <nav className="section-rail" aria-label="Sections on this page">
    <span className="section-rail-spine" aria-hidden="true"><span className="section-rail-progress" ref={progress} /></span>
    <ol>{sections.map((section, index) => <li key={index}>
      <button type="button" className="section-rail-link" aria-current={index === active ? 'location' : undefined}
        aria-label={`Section ${index + 1}: ${section.label}`} onClick={() => go(index)}>
        <span className="section-rail-tick" aria-hidden="true" />
        <span className="section-rail-num" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
        <span className="section-rail-name" aria-hidden="true">{section.label}</span>
      </button>
    </li>)}</ol>
  </nav>
}
