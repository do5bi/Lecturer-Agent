import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowRight, ArrowUpRight, Check, ChevronDown, ClipboardList } from 'lucide-react'
import { evidence, recommendations } from './demo'
import { WorkspaceLink } from './routes'
import { policiesFor } from './policyApi'
import { Dialog } from './ui'
import './decision-desk.css'

const entries = [
  {
    id: 'subnet-mask', priority: 'Priority recommendation', tone: 'urgent',
    problem: 'Subnet masks need reinforcement',
    impact: 'Two of three learners in the demo sample confused where the network ends and the host bits begin.',
    significance: 'Misplacing the host-bit boundary can produce the wrong subnet and address range.',
    outcome: 'Identify the network and host bits in a /27 prefix.',
    action: recommendations[0].action, sources: evidence,
    evidenceNote: 'Fictional practice observations.',
  },
  {
    id: 'host-range', priority: 'Follow-up recommendation', tone: 'watch',
    problem: 'Check which addresses learners exclude',
    impact: 'The demo sample gives no estimate of how many learners need this check.',
    significance: 'A correct host count can still hide confusion about which endpoints are reserved.',
    outcome: 'Identify the network and broadcast addresses and explain why they are excluded.',
    action: recommendations[1].action, sources: evidence.slice(0, 1),
    evidenceNote: 'Fictional practice context for the related subnetting exercise.',
  },
] as const

const reviewActions = [
  { label: 'Approve', status: 'Approved' },
  { label: 'Reject', status: 'Rejected' },
  { label: 'Request revision', status: 'Revision requested' },
] as const

type RecommendationId = typeof entries[number]['id']
type ReviewStatus = typeof reviewActions[number]['status']

export function TeachingDesk({ courseId }: { courseId: string }) {
  const [activeId, setActiveId] = useState<RecommendationId>(entries[0].id)
  const [reviews, setReviews] = useState<Partial<Record<RecommendationId, ReviewStatus>>>({})
  const [dialog, setDialog] = useState<'review' | 'draft' | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const shouldFocus = useRef(false)
  const entry = entries.find(item => item.id === activeId) ?? entries[0]
  const otherEntries = entries.filter(item => item.id !== activeId)

  useLayoutEffect(() => {
    if (!shouldFocus.current) return
    heading.current?.focus()
    shouldFocus.current = false
  }, [activeId])

  return (
    <section className="decision-desk" aria-label="Central Lecturer Agent">
      <section className="decision-detail" id="selected-recommendation" aria-labelledby="decision-problem">
        <div className="decision-priority-line">
          <span className={`decision-priority ${entry.tone}`}>{entry.priority}</span>
          {reviews[activeId] && <span role="status">Demo · {reviews[activeId]}</span>}
        </div>
        <h2 id="decision-problem" ref={heading} tabIndex={-1}>{entry.problem}</h2>
        <p className="decision-impact">{entry.impact}</p>
        <div className="decision-intervention">
          <h3>Suggested teaching action</h3>
          <p>{entry.action}</p>
          <button className="button primary-button" type="button" onClick={() => setDialog('review')}>Review recommendation <ArrowRight size={16} aria-hidden="true" /></button>
          <WorkspaceLink className="text-link decision-policy-link" href={policiesFor(courseId)}>Course academic policies</WorkspaceLink>
        </div>
      </section>

      <div className="decision-context">
        <details className="decision-disclosure decision-evidence" id="decision-evidence" key={entry.id + '-evidence'}>
          <summary>
            <span>Supporting evidence <small>· {entry.sources.length} {entry.sources.length === 1 ? 'reference' : 'references'}</small></span>
            <ChevronDown size={17} aria-hidden="true" />
          </summary>
          <div className="decision-disclosed">
            <p>{entry.evidenceNote}</p>
            <ul>{entry.sources.map(source => (
              <li key={source.title}>
                <details className="decision-source">
                  <summary>{source.title}<ChevronDown size={15} aria-hidden="true" /></summary>
                  <p>{source.detail}</p>
                </details>
              </li>
            ))}</ul>
          </div>
        </details>
        <details className="decision-disclosure decision-reason" key={entry.id + '-reason'}>
          <summary>Teaching significance <ChevronDown size={17} aria-hidden="true" /></summary>
          <div className="decision-disclosed">
            <p>{entry.significance}</p>
            <p><strong>Learning outcome.</strong> {entry.outcome}</p>
          </div>
        </details>
        <section className="other-recommendations" aria-labelledby="other-recommendations-title">
          <h2 id="other-recommendations-title">Other recommendations</h2>
          <ul>{otherEntries.map(item => (
            <li key={item.id}>
              <button type="button" className="decision-option" aria-controls="selected-recommendation decision-evidence"
                onClick={() => { shouldFocus.current = true; setActiveId(item.id) }}>
                <span>{item.problem}{reviews[item.id] && <small>{reviews[item.id]}</small>}</span>
                <ArrowRight size={16} aria-hidden="true" />
              </button>
            </li>
          ))}</ul>
        </section>
        <WorkspaceLink className="text-link decision-workspace" href="/lecturer/agent">Agent workspace preview <ArrowUpRight size={14} aria-hidden="true" /></WorkspaceLink>
      </div>

      {dialog === 'review' && <Dialog title="Review recommendation" onClose={() => setDialog(null)}>
        <p className="dialog-description">Review decisions are recorded while this demo desk is open.</p>
        <div className="decision-dialog-actions">
          {reviewActions.map(action => <button key={action.status} type="button"
            className={`button ${action.status === 'Approved' ? 'primary-button' : 'secondary-button'}`}
            onClick={() => { setReviews(current => ({ ...current, [activeId]: action.status })); setDialog(null) }}>
            {action.status === 'Approved' && <Check size={16} aria-hidden="true" />}{action.label}
          </button>)}
          <button type="button" className="button secondary-button" onClick={() => setDialog('draft')}><ClipboardList size={16} aria-hidden="true" /> Convert to a demo draft</button>
        </div>
      </Dialog>}
      {dialog === 'draft' && <Dialog title="Demo learning mission draft" onClose={() => setDialog(null)}>
        <p className="dialog-description">Draft preview for this recommendation.</p>
        <dl className="details-list">
          <div><dt>Draft title</dt><dd>{entry.problem}</dd></div>
          <div><dt>Practice instruction</dt><dd>{entry.action}</dd></div>
          <div><dt>Learning outcome</dt><dd>{entry.outcome}</dd></div>
        </dl>
        <button className="button secondary-button" type="button" onClick={() => setDialog('review')}>Back to review</button>
      </Dialog>}
    </section>
  )
}
