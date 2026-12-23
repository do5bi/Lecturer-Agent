import { useLayoutEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import { ChevronLeft, type LucideIcon } from 'lucide-react'
import { WorkspaceLink } from '../../features/lecturer/routes'
import { LogoDrawing, LogoName } from './Logo'
import './shell.css'

export type BarOption = {
  href: string
  /** Short, because the options share one line. */
  label: string
  /** The full name, for screen readers and the tooltip, when the label is a shorter form of it. */
  name?: string
  icon: LucideIcon
  active: boolean
}

/** The options of one place. Another `key` means another place, so its options replace the ones before it. */
export type BarPlace = {
  key: string
  label: string
  /** How far inside the workspace the place is: 0 for the main pages, 1 for an opened course, and so on. */
  depth: number
  back?: { href: string; label: string }
  options: BarOption[]
}

// How the options stand in the bar: with icons, as words, as closer words, or on a line of their own. The width of the
// window decides, so the bar looks the same in every place. Only a longer set of options goes one step further.
const layouts = ['full', 'text', 'tight', 'row']
const firstLayout = (width: number) => width >= 1560 ? 0 : width >= 1240 ? 1 : 3

/** The bar above every page of both workspaces: the logo, the options of the place that is open, and the tools. */
export function UpperBar({ home, place, children }: { home: string; place: BarPlace; children: ReactNode }) {
  const bar = useRef<HTMLElement>(null)
  const nav = useRef<HTMLElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const depth = useRef({ key: place.key, depth: place.depth, side: 0 })
  if (depth.current.key !== place.key) depth.current = { key: place.key, depth: place.depth, side: place.depth < depth.current.depth ? -1 : 1 }
  const signature = JSON.stringify([place.key, place.back?.label, place.options.map(option => [option.label, option.active])])

  useLayoutEffect(() => {
    const header = bar.current, line = nav.current, options = list.current
    if (!header?.parentElement || !line || !options) return
    let width = 0
    const fit = () => {
      for (const layout of layouts.slice(firstLayout(window.innerWidth))) {
        header.dataset.fit = layout
        if (line.scrollWidth <= line.clientWidth) break
      }
      // The blue marker stands behind the active option and glides to the next one. The list item is measured, because
      // the animation of an item does not change its own place in the list.
      const active = options.querySelector<HTMLElement>('[aria-current]')?.closest('li')
      options.toggleAttribute('data-marked', Boolean(active))
      if (!active) return
      options.style.setProperty('--mark-x', active.offsetLeft + 'px')
      options.style.setProperty('--mark-width', active.offsetWidth + 'px')
      line.scrollTo({ left: options.offsetLeft + active.offsetLeft + active.offsetWidth / 2 - line.clientWidth / 2 })
    }
    fit()
    void document.fonts.ready.then(fit)
    const resized = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width === width) return
      width = entry.contentRect.width
      fit()
    })
    resized.observe(header.parentElement)
    return () => resized.disconnect()
  }, [signature])

  return <header className="topbar" ref={bar}>
    <WorkspaceLink href={home} className="topbar-brand" aria-label="Cassandra home"><LogoDrawing className="logo-drawing" /><LogoName className="logo-name" /></WorkspaceLink>
    <nav className="topbar-nav" aria-label={place.label} ref={nav}>
      <div className="bar-place" key={place.key} style={{ '--side': depth.current.side } as CSSProperties}>
        {place.back && <WorkspaceLink href={place.back.href} className="bar-back"><ChevronLeft size={17} aria-hidden="true" />{place.back.label}</WorkspaceLink>}
        <ul className="bar-options" ref={list}>{place.options.map((option, index) => <li key={option.href} style={{ '--i': index } as CSSProperties}>
          <WorkspaceLink href={option.href} className="bar-option" aria-current={option.active ? 'page' : undefined}
            aria-label={option.name} title={option.name}><option.icon size={17} strokeWidth={2} aria-hidden="true" />{option.label}</WorkspaceLink>
        </li>)}</ul>
      </div>
    </nav>
    <div className="topbar-tools">{children}</div>
  </header>
}
