import { useId, type ReactNode } from 'react'
import './shell.css'

/**
 * One function of a page. Every page is a PageHead and one or more of these, and each fills the screen on its own.
 * The left side names the function and holds its controls. The card at the right holds the content.
 */
export function Sheet({ title, id, note, actions, aside, className, children }: {
  title: string; id?: string; note?: ReactNode; actions?: ReactNode; aside?: ReactNode; className?: string; children: ReactNode
}) {
  const generated = useId()
  const heading = id ?? generated
  return <section className={'sheet' + (className ? ' ' + className : '')} aria-labelledby={heading}>
    <div className="sheet-head">
      <span className="sheet-num" aria-hidden="true" />
      <h2 id={heading}>{title}</h2>
      {note && <p>{note}</p>}
      {actions && <div className="sheet-actions">{actions}</div>}
      {aside}
    </div>
    <div className="sheet-body">{children}</div>
  </section>
}
