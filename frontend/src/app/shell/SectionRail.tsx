import { useEffect, useRef, useState, type RefObject } from 'react'
import './shell.css'

type Section = { label: string; sheet: HTMLElement }

function findSections(scroller: HTMLElement): Section[] {
  return Array.from(scroller.querySelectorAll<HTMLElement>('.sheet'))
    .map(sheet => ({ sheet, label: sheet.dataset.label ?? sheet.querySelector('h2')?.textContent?.trim().replace(/\s+/g, ' ') ?? '' }))
    .filter(section => section.label)
}

const same = (a: Section[], b: Section[]) => a.length === b.length && a.every((item, index) => item.sheet === b[index].sheet && item.label === b[index].label)

/**
 * The numbered list of a page's sheets, fixed beside the content. The page scrolls freely: the marked number only
 * follows the reader. It reads the sheets from the page itself. A page with a single function has no list.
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
    observer.observe(area, { childList: true, subtree: true, characterData: true })
    return () => { cancelAnimationFrame(frame); observer.disconnect() }
  }, [scroller, path])

  useEffect(() => {
    const area = scroller.current
    if (!area || sections.length < 2) return
    let frame = 0
    const track = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const range = area.scrollHeight - area.clientHeight
        const ratio = range > 0 ? Math.min(1, Math.max(0, area.scrollTop / range)) : 1
        if (progress.current) progress.current.style.transform = `scaleY(${ratio})`
        const { top, bottom } = area.getBoundingClientRect()
        const middle = (top + bottom) / 2
        let current = 0
        sections.forEach((section, index) => { if (section.sheet.getBoundingClientRect().top <= middle) current = index })
        setActive(current)
      })
    }
    track()
    area.addEventListener('scroll', track, { passive: true })
    const resized = new ResizeObserver(track)
    resized.observe(area)
    sections.forEach(section => resized.observe(section.sheet))
    return () => { cancelAnimationFrame(frame); area.removeEventListener('scroll', track); resized.disconnect() }
  }, [scroller, sections])

  if (sections.length < 2) return null

  function go(index: number) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    sections[index].sheet.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  }

  // One sheet in three is brown in shell.css, so the list changes its colours with the sheet behind it.
  const tone = active % 3 === 1 ? 'panel' : undefined
  return <nav className="section-rail" aria-label="Sections on this page" data-tone={tone}>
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
