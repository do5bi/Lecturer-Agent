import { useMemo, useState } from 'react'
import { Check, FlaskConical, Lock, Sparkles } from 'lucide-react'
import { errorMessage } from '../../app/api'
import { useResource, type Course } from '../lecturer/courseApi'
import { updateWorkspaceQuery, useWorkspaceQuery } from '../lecturer/routes'
import { Dialog, Pill } from '../lecturer/ui'
import { Sheet } from '../../app/shell/Sheet'
import {
  approveIntervention, courseEndpoint, impactEndpoint, levelLabels, levelTone, percent,
  type Impact, type Insight, type Insights, type Intervention, type KnowledgeMap, type Level, type MapNode, type Snapshot, type Summary,
} from './analyticsApi'
import { provenanceBadge } from './provenance'
import './analytics.css'

type Props = {
  courses: Course[]
  loading: boolean
  error: string
  retry: () => void
  csrf: string
  selectedCourseId?: string
}

export function LearningAnalytics({ courses, loading, error, retry, csrf, selectedCourseId }: Props) {
  const course = courses.find(item => item.id === selectedCourseId)
  if (!course) {
    return <section className="analytics-page">
      <h1 id="workspace-title" tabIndex={-1}>Learning Analytics</h1>
      {loading ? <p role="status">Loading your courses…</p>
        : error ? <p className="course-error" role="alert">{error} <button className="plain-button" type="button" onClick={retry}>Try again</button></p>
        : <p>Select a course with the course switcher to see its learning analytics.</p>}
    </section>
  }
  return <CourseAnalytics key={course.id} course={course} csrf={csrf} />
}

function CourseAnalytics({ course, csrf }: { course: Course; csrf: string }) {
  const params = useWorkspaceQuery()
  const asOf = params.get('as_of') ?? undefined
  const [revision, setRevision] = useState(0)
  const snapshots = useResource<Snapshot[]>(courseEndpoint(course.id, 'snapshots'), revision)
  const summary = useResource<Summary>(courseEndpoint(course.id, 'summary', asOf), revision)
  const map = useResource<KnowledgeMap>(courseEndpoint(course.id, 'knowledge-map', asOf), revision)
  const insights = useResource<Insights>(courseEndpoint(course.id, 'insights', asOf), revision)
  const interventions = useResource<Intervention[]>(courseEndpoint(course.id, 'interventions'), revision)
  const [pending, setPending] = useState<{ id: string; title: string; action: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [approveError, setApproveError] = useState('')
  const [selectedIntervention, setSelectedIntervention] = useState<string | null>(null)
  const badge = summary.state === 'ready' ? provenanceBadge(summary.data.data_provenance) : null
  const archived = course.status === 'archived'
  // Weeks are counted from the first evidence, so a new course has weeks that have not happened yet.
  const today = new Date().toISOString().slice(0, 10)

  async function approve() {
    if (!pending) return
    setBusy(true)
    setApproveError('')
    try {
      const item = await approveIntervention(course.id, pending.id, asOf, csrf)
      setSelectedIntervention(item.id)
      setPending(null)
      setRevision(value => value + 1)
    } catch (caught) {
      setApproveError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }
  const askApproval = (insight: { id: string; title: string; action: string }) => { setApproveError(''); setPending(insight) }

  return <div className="analytics-page">
    <section className="sheet analytics-start" aria-labelledby="workspace-title">
    <header className="analytics-head">
      <div>
        <h1 id="workspace-title" tabIndex={-1}>Learning Analytics</h1>
        <p className="analytics-meta"><strong>{course.code} · {course.name}</strong>
          {badge && <Pill tone="watch"><FlaskConical size={12} aria-hidden="true" /> {badge}</Pill>}</p>
      </div>
      <div className="snapshot-picker" role="group" aria-label="Replay estimates as of">
        {snapshots.state === 'ready' && snapshots.data.filter(item => item.as_of <= today).map(item => <button type="button" key={item.as_of}
          aria-pressed={asOf === item.as_of} onClick={() => updateWorkspaceQuery({ as_of: item.as_of })}>
          {item.label}<small>{item.as_of}</small></button>)}
        <button type="button" aria-pressed={!asOf} onClick={() => updateWorkspaceQuery({ as_of: '' })}>Today<small>live</small></button>
      </div>
    </header>

    <aside className="privacy-boundary" aria-label="Privacy boundary">
      <Lock size={16} aria-hidden="true" />
      <div>
        <strong>Privacy boundary</strong>
        <p>{summary.state === 'ready' ? summary.data.privacy : 'You see aggregates of students who chose to share.'}</p>
        <p>{summary.state === 'ready' ? summary.data.notice : 'Estimates from learning evidence, not official grades.'}</p>
      </div>
    </aside>

    {summary.state === 'error' && <p className="course-error" role="alert">{summary.message} <button type="button" className="plain-button" onClick={() => setRevision(value => value + 1)}>Try again</button></p>}
    {summary.state === 'loading' && <p role="status">Loading estimates…</p>}
    {summary.state === 'ready' && <Monitoring summary={summary.data} />}
    </section>

    <Sheet className="sheet-wide" id="analytics-map" title="Knowledge map" note="Which concept builds on which, and how strong the class is in each.">
      {map.state === 'loading' && <p role="status">Loading the knowledge map…</p>}
      {map.state === 'error' && <p className="course-error" role="alert">{map.message}</p>}
      {map.state === 'ready' && <ConceptMap data={map.data} archived={archived} onApprove={askApproval} />}
    </Sheet>

    <Sheet id="analytics-insights" title="Suggested actions" note="Rule-based suggestions from the aggregates above. Nothing is applied until you approve it.">
      {insights.state === 'loading' && <p role="status">Loading suggestions…</p>}
      {insights.state === 'error' && <p className="course-error" role="alert">{insights.message}</p>}
      {insights.state === 'ready' && (insights.data.insights.length
        ? <ul className="insight-list">{insights.data.insights.map(item => <InsightCard key={item.id} insight={item}
          approved={interventions.state === 'ready' && interventions.data.some(entry => entry.insight_id === item.id)}
          archived={archived} onApprove={() => askApproval(item)} />)}</ul>
        : <p className="analytics-empty">No suggestions at this point. Estimates do not show a group-level gap.</p>)}
    </Sheet>

    <Sheet className="sheet-wide" id="analytics-impact" title="Intervention impact" note="What changed after an action you approved.">
      {interventions.state === 'ready' && !interventions.data.length && <p className="analytics-empty">Approve a suggested action to track its impact here.</p>}
      {interventions.state === 'ready' && !!interventions.data.length && <>
        <div className="intervention-tabs" role="group" aria-label="Approved interventions">
          {interventions.data.map(item => <button type="button" key={item.id}
            aria-pressed={(selectedIntervention ?? interventions.data[0].id) === item.id}
            onClick={() => setSelectedIntervention(item.id)}>{item.concept.name}<small>from {item.created_at.slice(0, 10)}</small></button>)}
        </div>
        <ImpactView key={(selectedIntervention ?? interventions.data[0].id) + (asOf ?? '')}
          id={selectedIntervention ?? interventions.data[0].id} asOf={asOf} revision={revision} />
      </>}
    </Sheet>

    {pending && <Dialog title="Approve intervention" onClose={() => !busy && setPending(null)}>
      <div className="approve-dialog">
        <p><strong>{pending.title}</strong></p>
        <p>{pending.action}</p>
        <p className="analytics-hint">Approving records your decision and the sharing students it applies to, so its impact can be measured on fresh questions.
          {asOf ? ` It takes effect from the replayed date ${asOf}.` : ''} Nothing is sent to students automatically.</p>
        {approveError && <p className="course-error" role="alert">{approveError}</p>}
        <div className="approve-actions">
          <button type="button" className="button secondary-button" disabled={busy} onClick={() => setPending(null)} data-initial-focus>Cancel</button>
          <button type="button" className="button primary-button" disabled={busy} onClick={() => void approve()}>{busy ? 'Approving…' : 'Approve intervention'}</button>
        </div>
      </div>
    </Dialog>}
  </div>
}

function Count({ label, value, minGroup, tone }: { label: string; value: number | null; minGroup: number; tone?: string }) {
  return <div className={'analytics-card' + (tone ? ' tone-' + tone : '')}>
    <dt>{label}</dt>
    <dd>{value ?? <span className="suppressed" title={`Hidden because the group is smaller than ${minGroup}`}>Hidden</span>}</dd>
    {value === null && <small>Fewer than {minGroup} students</small>}
  </div>
}

function Monitoring({ summary }: { summary: Summary }) {
  return <section className="analytics-section" aria-labelledby="analytics-monitoring">
    <h2 id="analytics-monitoring">Monitoring</h2>
    <dl className="analytics-cards">
      <Count label="Enrolled" value={summary.enrolled} minGroup={summary.min_group} />
      <Count label="On track" value={summary.on_track} minGroup={summary.min_group} tone="good" />
      <Count label="Need support" value={summary.need_support} minGroup={summary.min_group} tone="urgent" />
    </dl>
    <p className="analytics-hint">{summary.sharing} of {summary.enrolled} enrolled students share progress. Estimates use only their evidence.</p>
    <ul className="mastery-bars" aria-label="Estimated class mastery by concept">
      {summary.concepts.map(item => <li key={item.id}>
        <span className="mastery-name">{item.name}</span>
        <span className="mastery-track" aria-hidden="true">
          {item.value !== null && <span className={'mastery-fill level-' + item.level} style={{ width: Math.max(2, item.value * 100) + '%' }} />}
        </span>
        <span className="mastery-value">{item.value !== null ? percent(item.value) : ''} <Pill tone={levelTone[item.level]}>{levelLabels[item.level]}</Pill></span>
      </li>)}
    </ul>
    <div className="analytics-columns on-panel">
      <div>
        <h3>Common errors <small>last 21 days</small></h3>
        {summary.common_errors.length ? <ul className="analytics-list">{summary.common_errors.map(item =>
          <li key={item.concept.id + item.misconception}><strong>{item.label}</strong> in {item.concept.name}<span>{item.students} students</span></li>)}</ul>
          : <p className="analytics-empty">None shared by {summary.min_group} or more students.</p>}
      </div>
      <div>
        <h3>Likely root causes</h3>
        {summary.root_causes.length ? <ul className="analytics-list">{summary.root_causes.map(item =>
          <li key={item.kind + item.prerequisite.id + item.concept.id}>
            {item.kind === 'likely_cause'
              ? <><strong>{item.prerequisite.name}</strong> → {item.concept.name}</>
              : <>Verify <strong>{item.prerequisite.name}</strong> before {item.concept.name}</>}
            <span>{item.students} students</span></li>)}</ul>
          : <p className="analytics-empty">No group-level root cause at this point.</p>}
      </div>
    </div>
  </section>
}

const NODE_W = 168, NODE_H = 58, GAP_X = 74, GAP_Y = 34

function layout(nodes: MapNode[]) {
  const depth = new Map<string, number>()
  const visit = (node: MapNode, trail: Set<string>): number => {
    if (depth.has(node.id)) return depth.get(node.id)!
    if (trail.has(node.id)) return 0
    trail.add(node.id)
    const parents = node.prerequisites.map(id => nodes.find(item => item.id === id)).filter(Boolean) as MapNode[]
    const value = parents.length ? Math.max(...parents.map(parent => visit(parent, trail))) + 1 : 0
    depth.set(node.id, value)
    return value
  }
  nodes.forEach(node => visit(node, new Set()))
  const columns: MapNode[][] = []
  nodes.forEach(node => { (columns[depth.get(node.id)!] ??= []).push(node) })
  const tallest = Math.max(1, ...columns.map(column => column.length))
  const height = tallest * NODE_H + (tallest - 1) * GAP_Y
  const position = new Map<string, { x: number; y: number }>()
  columns.forEach((column, index) => {
    const offset = (height - (column.length * NODE_H + (column.length - 1) * GAP_Y)) / 2
    column.forEach((node, row) => position.set(node.id, { x: index * (NODE_W + GAP_X), y: offset + row * (NODE_H + GAP_Y) }))
  })
  return { position, width: columns.length * NODE_W + (columns.length - 1) * GAP_X, height }
}

function ConceptMap({ data, archived, onApprove }: {
  data: KnowledgeMap; archived: boolean; onApprove: (insight: { id: string; title: string; action: string }) => void
}) {
  const { position, width, height } = useMemo(() => layout(data.nodes), [data.nodes])
  const [selected, setSelected] = useState<string | null>(null)
  const node = data.nodes.find(item => item.id === selected)
  const pad = 8
  return <div className="concept-map">
    <div className="concept-map-canvas">
      <svg viewBox={`${-pad} ${-pad} ${width + pad * 2} ${height + pad * 2}`} role="group" aria-label="Concept graph. Select a concept for details.">
        <defs><marker id="map-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" className="map-arrow" /></marker></defs>
        {data.edges.map(edge => {
          const from = position.get(edge.from), to = position.get(edge.to)
          if (!from || !to) return null
          return <line key={edge.from + edge.to} className="map-edge" markerEnd="url(#map-arrow)"
            x1={from.x + NODE_W} y1={from.y + NODE_H / 2} x2={to.x - 3} y2={to.y + NODE_H / 2} />
        })}
        {data.nodes.map(item => {
          const at = position.get(item.id)!
          return <g key={item.id} className={'map-node level-' + item.level + (selected === item.id ? ' selected' : '')}
            transform={`translate(${at.x} ${at.y})`} role="button" tabIndex={0} aria-pressed={selected === item.id}
            aria-label={`${item.name}: ${levelLabels[item.level]}${item.value !== null ? ', ' + percent(item.value) : ''}`}
            onClick={() => setSelected(item.id)}
            onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setSelected(item.id) } }}>
            <rect width={NODE_W} height={NODE_H} rx={11} />
            <text x={NODE_W / 2} y={24} textAnchor="middle" className="map-node-name">{item.name}</text>
            <text x={NODE_W / 2} y={43} textAnchor="middle" className="map-node-value">
              {item.value !== null ? percent(item.value) + ' · ' : ''}{levelLabels[item.level]}</text>
          </g>
        })}
      </svg>
      <ul className="map-legend" aria-label="Legend">
        {(['strong', 'developing', 'weak', 'not_assessed'] as Level[]).map(level => <li key={level}><span className={'swatch level-' + level} />{levelLabels[level]}</li>)}
      </ul>
    </div>
    <div className="concept-detail" aria-live="polite">
      {!node ? <p className="analytics-empty">Select a concept to see its estimated mastery, common error, likely root cause and suggested action.</p> : <>
        <h3>{node.name}</h3>
        <p><Pill tone={levelTone[node.level]}>{levelLabels[node.level]}</Pill> {node.value !== null && <strong>{percent(node.value)}</strong>}
          {node.assessed ? <span className="analytics-hint"> across {node.assessed} assessed students</span> : null}</p>
        <dl>
          <dt>Top common error</dt>
          <dd>{node.top_error ? `${node.top_error.label} (${node.top_error.students} students)` : 'None shared by enough students.'}</dd>
          <dt>Likely root cause</dt>
          <dd>{node.root_cause ? (node.root_cause.kind === 'likely_cause'
            ? `${node.root_cause.prerequisite.name} (${node.root_cause.students} students weak in both)`
            : `Unverified: ${node.root_cause.prerequisite.name} was never assessed`) : 'None at group level.'}</dd>
          {!!node.explains.length && <><dt>Prerequisite for</dt><dd>Likely cause of difficulty in {node.explains.map(item => item.name).join(', ')}</dd></>}
          <dt>Suggested action</dt>
          <dd>{node.suggestion ? node.suggestion.action : 'No action suggested.'}</dd>
        </dl>
        <p className="verify-note">{data.verify_note}</p>
        {node.suggestion && !archived && <button type="button" className="button primary-button"
          onClick={() => onApprove({ id: node.suggestion!.insight_id, title: node.name, action: node.suggestion!.action })}>
          <Check size={15} aria-hidden="true" /> Approve intervention</button>}
      </>}
    </div>
  </div>
}

function InsightCard({ insight, approved, archived, onApprove }: { insight: Insight; approved: boolean; archived: boolean; onApprove: () => void }) {
  return <li className={'insight-card kind-' + insight.kind}>
    <div className="insight-body">
      <p className="insight-kind"><Sparkles size={13} aria-hidden="true" /> {insight.kind.replace('_', ' ')} · {insight.students} students</p>
      <h3>{insight.title}</h3>
      <p>{insight.evidence}</p>
      <p className="insight-action"><strong>Suggested:</strong> {insight.action}</p>
    </div>
    {approved ? <Pill tone="good"><Check size={12} aria-hidden="true" /> Approved</Pill>
      : !archived && <button type="button" className="button secondary-button" onClick={onApprove}>Approve intervention</button>}
  </li>
}

function Bar({ label, value, tone }: { label: string; value: number | null; tone: string }) {
  return <div className="impact-bar">
    <span>{label}</span>
    <span className="mastery-track" aria-hidden="true">{value !== null && <span className={'mastery-fill ' + tone} style={{ width: Math.max(2, value * 100) + '%' }} />}</span>
    <strong>{percent(value)}</strong>
  </div>
}

function ImpactView({ id, asOf, revision }: { id: string; asOf?: string; revision: number }) {
  const impact = useResource<Impact>(impactEndpoint(id, asOf), revision)
  if (impact.state === 'loading') return <p role="status">Measuring impact…</p>
  if (impact.state === 'error') return <p className="course-error" role="alert">{impact.message}</p>
  const data = impact.data
  const before = data.as_of <= data.intervention.created_at
  return <div className="impact-view">
    <p className="impact-description"><strong>{data.intervention.concept.name}:</strong> {data.intervention.description}
      <span className="analytics-hint"> Approved for {data.intervention.targets} sharing students, effective {data.intervention.created_at.slice(0, 10)}.</span></p>
    {before ? <p className="analytics-empty">This snapshot is before the intervention. Choose a later week to see its impact.</p> : <>
      <div className="impact-grid">
        <div className="impact-group">
          <h3>Class average <small>{data.paired} students with before and after estimates</small></h3>
          <Bar label="Before" value={data.class_pre} tone="impact-before" />
          <Bar label="After (fresh questions)" value={data.class_post} tone="impact-after" />
          <p className="impact-gain">Normalized gain <strong>{data.normalized_gain === null ? '—' : data.normalized_gain.toFixed(2)}</strong></p>
        </div>
        {data.students.map(row => <div className="impact-group" key={row.label}>
          <h3>{row.label} <small>{row.fresh_attempts} fresh attempts</small></h3>
          <Bar label="Before" value={row.pre} tone="impact-before" />
          <Bar label="After" value={row.post} tone="impact-after" />
          <p className="impact-gain">Gain <strong>{row.normalized_gain === null ? 'needs 2+ fresh attempts' : row.normalized_gain.toFixed(2)}</strong></p>
        </div>)}
      </div>
    </>}
    <p className="impact-caveat">{data.caveat} “After” uses only questions each student had not seen before the intervention.</p>
  </div>
}
