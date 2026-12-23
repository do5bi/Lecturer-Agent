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

let latest: ViewTransition | undefined

/**
 * The browser shows a picture of the page during the effect, so the page itself takes no presses. A press ends the
 * effect at once, and goes on to the control under it.
 */
function passPressesOn(transition: ViewTransition) {
  async function pass(event: globalThis.MouseEvent) {
    if (event.target !== document.documentElement) return
    await transition.finished
    const control = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('a, button, input, select, textarea, summary, label')
    control?.focus({ preventScroll: true })
    control?.dispatchEvent(new globalThis.MouseEvent('click', event))
  }
  function end() {
    document.addEventListener('click', pass, { capture: true, once: true })
    transition.skipTransition()
  }
  document.addEventListener('pointerdown', end, { capture: true, once: true })
  void transition.finished.finally(() => document.removeEventListener('pointerdown', end, true))
}

/**
 * Spreads the next theme over the page from the pressed control, where the browser supports view transitions.
 * `persist` saves the choice. It runs only after the browser has captured the old page: saving re-renders the
 * workspace with the new theme, and an earlier call would change the whole page before the spread starts.
 */
export function switchTheme(next: Theme, origin: HTMLElement, persist: () => void) {
  const root = document.documentElement
  const apply = () => { root.dataset.theme = next }
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (!document.startViewTransition || reduced || next === readTheme()) {
    apply()
    persist()
    return
  }
  const box = origin.getBoundingClientRect()
  const x = box.left + box.width / 2
  const y = box.top + box.height / 2
  const farthestCorner = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y))
  root.style.setProperty('--spread-x', x + 'px')
  root.style.setProperty('--spread-y', y + 'px')
  root.style.setProperty('--spread-r', farthestCorner + 'px')
  root.classList.add('theme-switching')
  const transition = document.startViewTransition(apply)
  latest = transition
  passPressesOn(transition)
  void transition.updateCallbackDone.then(persist, persist)
  // A second press skips the first transition, which must not end the effect of the second.
  void transition.finished.finally(() => { if (latest === transition) root.classList.remove('theme-switching') })
}

/** The same effect for the Light, Dark and System options. "system" follows the device. */
export function switchAppearance<T extends Theme | 'system'>(value: T, origin: HTMLElement, persist: (value: T) => void) {
  const device: Theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  switchTheme(value === 'system' ? device : value, origin, () => persist(value))
}

export function ThemeToggle({ onChange, disabled }: { onChange?: (theme: Theme) => void; disabled?: boolean }) {
  const theme = useResolvedTheme()
  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  const label = next === 'light' ? 'Switch to light theme' : 'Switch to dark theme'
  function toggle(event: MouseEvent<HTMLButtonElement>) {
    switchTheme(next, event.currentTarget, () => onChange?.(next))
  }
  return <button type="button" className="theme-toggle" aria-label={label} title={label} disabled={disabled} onClick={toggle}>
    <span className="theme-toggle-icon" data-hidden={theme === 'dark' ? undefined : ''}><Sun size={19} aria-hidden="true" /></span>
    <span className="theme-toggle-icon" data-hidden={theme === 'dark' ? '' : undefined}><Moon size={19} aria-hidden="true" /></span>
  </button>
}
