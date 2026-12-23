import type { ReactNode, Ref } from 'react'
import './shell.css'

/**
 * The title band at the top of every page of both workspaces. It always has the same height and the same places:
 * the name of what is open, one line about it, and its actions at the right.
 */
export function PageHead({ title, detail, actions, id = 'workspace-title', titleRef }: {
  title: string; detail?: ReactNode; actions?: ReactNode; id?: string; titleRef?: Ref<HTMLHeadingElement>
}) {
  return <header className="page-head">
    <h1 id={id} tabIndex={-1} ref={titleRef}>{title}</h1>
    <div className="page-head-detail">{detail}</div>
    {actions && <div className="page-head-actions">{actions}</div>}
  </header>
}
