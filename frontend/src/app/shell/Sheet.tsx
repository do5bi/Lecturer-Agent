import { useId, type ReactNode } from 'react'
import './shell.css'

/**
 * One function of a page. It fills the screen on its own, and the next one takes over on scroll (see shell.css).
 * `top` is for the page title, which belongs to the first sheet.
 */
export function Sheet({ title, id, note, actions, top, className, children }: {
  title: string; id?: string; note?: ReactNode; actions?: ReactNode; top?: ReactNode; className?: string; children: ReactNode
}) {
  const generated = useId()
  const heading = id ?? generated
  return <section className={'sheet' + (className ? ' ' + className : '')} aria-labelledby={heading}>
    {top && <div className="sheet-top">{top}</div>}
    <div className="sheet-main">
      <header className="sheet-head">
        <span className="sheet-num" aria-hidden="true" />
        <h2 id={heading}>{title}</h2>
        {note && <p>{note}</p>}
        {actions && <div className="sheet-actions">{actions}</div>}
      </header>
      <div className="sheet-body">{children}</div>
    </div>
  </section>
}
