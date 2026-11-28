import { useEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

export function Dialog({ title, onClose, children, className = '' }: {
  title: string
  onClose: () => void
  children: ReactNode
  className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    const previous = document.activeElement
    dialog?.showModal()
    dialog?.querySelector<HTMLElement>('[data-initial-focus]')?.focus()
    return () => {
      dialog?.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus()
    }
  }, [])
  return (
    <dialog ref={ref} className={`dialog ${className}`} aria-label={title}
      onCancel={event => { event.preventDefault(); onClose() }}
      onClick={event => { if (event.target === event.currentTarget) onClose() }}>
      <div className="dialog-inner">
        <div className="dialog-heading">
          <h2>{title}</h2>
          <button className="icon-button" type="button" onClick={onClose} aria-label={`Close ${title}`}><X /></button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function Pill({ children, tone = 'neutral' }: { children: ReactNode, tone?: string }) {
  return <span className={`pill tone-${tone}`}>{children}</span>
}

export function Meter({ value, max = 100, label, tone = 'good' }: { value: number, max?: number, label: string, tone?: string }) {
  return <progress className={`meter tone-${tone}`} value={value} max={max} aria-label={label} />
}
