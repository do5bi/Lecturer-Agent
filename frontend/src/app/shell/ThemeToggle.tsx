import { useSyncExternalStore, type MouseEvent } from 'react'
import './shell.css'
import { Moon, Sun } from 'lucide-react'

export type Theme = 'light' | 'dark'

function subscribe(listener: () => void) {
  const observer = new MutationObserver(listener)
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  return () => observer.disconnect()
}

const readTheme = (): Theme => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'

/** The theme that is applied right now, after any "system" preference has been resolved. */
export function useResolvedTheme() {
  return useSyncExternalStore(subscribe, readTheme, () => 'light' as Theme)
}

/**
 * Switches the theme with a circle that grows from the button, where the browser supports view transitions.
 * `apply` must change the document synchronously; `persist` may save the choice afterwards.
 */
export function switchTheme(next: Theme, origin: HTMLElement, persist?: (theme: Theme) => void) {
  const root = document.documentElement
  const apply = () => { root.dataset.theme = next }
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (!document.startViewTransition || reduced) {
    apply()
    persist?.(next)
    return
  }
  const box = origin.getBoundingClientRect()
  const x = box.left + box.width / 2
  const y = box.top + box.height / 2
  const radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y))
  root.style.setProperty('--reveal-x', x + 'px')
  root.style.setProperty('--reveal-y', y + 'px')
  root.style.setProperty('--reveal-r', radius + 'px')
  root.classList.add('theme-switching')
  const transition = document.startViewTransition(apply)
  void transition.finished.finally(() => root.classList.remove('theme-switching'))
  persist?.(next)
}

export function ThemeToggle({ onChange, disabled }: { onChange?: (theme: Theme) => void; disabled?: boolean }) {
  const theme = useResolvedTheme()
  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  const label = next === 'light' ? 'Switch to light theme' : 'Switch to dark theme'
  function toggle(event: MouseEvent<HTMLButtonElement>) {
    switchTheme(next, event.currentTarget, onChange)
  }
  return <button type="button" className="theme-toggle" aria-label={label} title={label} disabled={disabled} onClick={toggle}>
    <span className="theme-toggle-icon" data-hidden={theme === 'dark' ? undefined : ''}><Sun size={19} aria-hidden="true" /></span>
    <span className="theme-toggle-icon" data-hidden={theme === 'dark' ? '' : undefined}><Moon size={19} aria-hidden="true" /></span>
  </button>
}
