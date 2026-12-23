import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import './shell.css'

type Section = { label: string; sheet: HTMLElement }

function findSections(scroller: HTMLElement): Section[] {
  return Array.from(scroller.querySelectorAll<HTMLElement>('.sheet'))
    .map(sheet => ({ sheet, label: sheet.querySelector('h2')?.textContent?.trim().replace(/\s+/g, ' ') ?? '' }))
    .filter(section => section.label)
}

const same = (a: Section[], b: Section[]) => a.length === b.length && a.every((item, index) => item.sheet === b[index].sheet && item.label === b[index].label)

/**
 * The numbers of a page's sheets, fixed beside the content. The page scrolls freely: the marked number only follows
 * the reader, and a press on a number goes to its sheet. A page with a single function has no numbers.
 */
export function SectionRail({ scroller, path }: { scroller: RefObject<HTMLElement | null>; path: string }) {
  const [sections, setSections] = useState<Section[]>([])
  const [active, setActive] = useState(0)
  const list = useRef<HTMLOListElement>(null)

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
        // The sheet at the middle of the screen is the one being read. At the very end of the page it is the last one.
        const { top, bottom } = area.getBoundingClientRect()
        const middle = (top + bottom) / 2
        let current = 0
        sections.forEach((section, index) => { if (section.sheet.getBoundingClientRect().top <= middle) current = index })
        if (area.scrollTop > 0 && area.scrollTop + area.clientHeight >= area.scrollHeight - 2) current = sections.length - 1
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

  // The same blue marker as in the upper bar. It glides from number to number.
  useLayoutEffect(() => {
    const current = list.current?.querySelector<HTMLElement>('[aria-current]')
    if (current) list.current?.style.setProperty('--mark-y', current.offsetTop + 'px')
  }, [active, sections])

  if (sections.length < 2) return null

  function go(index: number) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    // The first sheet stands under the title band, so its number goes back to the top of the page.
    if (index === 0) scroller.current?.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })
    else sections[index].sheet.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
  }

  return <nav className="section-rail" aria-label="Sections on this page">
    <ol ref={list}>{sections.map((section, index) => <li key={index}>
      <button type="button" className="section-rail-link" aria-current={index === active ? 'location' : undefined}
        aria-label={`Section ${index + 1}: ${section.label}`} onClick={() => go(index)}>
        <span aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
        <span className="section-rail-name" aria-hidden="true">{section.label}</span>
      </button>
    </li>)}</ol>
  </nav>
}
