import { drawing, wordmark } from './logoPaths'
import './shell.css'

/** The drawing of the logo. Its brown disc is left out, because it always stands on a brown block. The tab icon keeps the disc. */
export function LogoDrawing({ className }: { className?: string }) {
  return <svg className={className} viewBox="32 85 288 183" aria-hidden="true"><path fill="var(--cream)" d={drawing} /></svg>
}

export function LogoName({ className }: { className?: string }) {
  return <svg className={className} viewBox="6 8 1016 169" aria-hidden="true"><path fill="var(--blue)" d={wordmark} /></svg>
}
