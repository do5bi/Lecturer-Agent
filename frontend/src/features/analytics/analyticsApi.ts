import { apiJson } from '../../app/api'

export const analyticsPath = '/lecturer/analytics'
export const analyticsFor = (courseId: string) => analyticsPath + '?' + new URLSearchParams({ course_id: courseId })

export type Level = 'strong' | 'developing' | 'weak' | 'not_assessed' | 'suppressed'
export type ConceptRef = { id: string; name: string }
export type Snapshot = { label: string; as_of: string }

export type ConceptMastery = ConceptRef & { value: number | null; level: Level; assessed: number | null }

export type Summary = {
  course_id: string
  as_of: string
  notice: string
  privacy: string
  min_group: number
  data_provenance: string[]
  enrolled: number
  sharing: number
  on_track: number | null
  need_support: number | null
  not_assessed: number | null
  concepts: ConceptMastery[]
  common_errors: { concept: ConceptRef; misconception: string; label: string; students: number }[]
  root_causes: { kind: 'likely_cause' | 'verify_first'; prerequisite: ConceptRef; concept: ConceptRef; students: number }[]
}

export type MapNode = ConceptMastery & {
  prerequisites: string[]
  top_error: { label: string; students: number } | null
  root_cause: { kind: 'likely_cause' | 'verify_first'; prerequisite: ConceptRef; students: number } | null
  explains: ConceptRef[]
  suggestion: { insight_id: string; action: string } | null
}

export type KnowledgeMap = {
  course_id: string
  as_of: string
  notice: string
  verify_note: string
  data_provenance: string[]
  nodes: MapNode[]
  edges: { from: string; to: string }[]
}

export type Insight = {
  id: string
  kind: 'root_cause' | 'verify_first' | 'low_mastery' | 'common_error'
  concept: ConceptRef
  related_concept: ConceptRef | null
  title: string
  evidence: string
  action: string
  students: number
  requires_approval: true
}

export type Insights = { course_id: string; as_of: string; notice: string; insights: Insight[] }

export type Intervention = {
  id: string
  course_id: string
  concept: ConceptRef
  insight_id: string
  description: string
  created_at: string
  approved_at: string
  targets: number
}

export type Impact = {
  intervention: Intervention
  as_of: string
  students: { label: string; pre: number | null; post: number | null; fresh_attempts: number; normalized_gain: number | null }[]
  paired: number
  class_pre: number | null
  class_post: number | null
  normalized_gain: number | null
  caveat: string
}

export type StudentProgressView = {
  course_id: string
  as_of: string
  status: 'need_support' | 'on_track' | 'not_assessed'
  notice: string
  data_provenance: string[]
  concepts: { id: string; name: string; mastery: number | null; level: Level; attempts: number }[]
  suggestions: string[]
}

const withAsOf = (path: string, asOf?: string) => asOf ? path + '?' + new URLSearchParams({ as_of: asOf }) : path
export const courseEndpoint = (courseId: string, view: string, asOf?: string) =>
  withAsOf(`/analytics/courses/${courseId}/${view}`, asOf)
export const impactEndpoint = (id: string, asOf?: string) => withAsOf(`/analytics/interventions/${id}/impact`, asOf)
export const studentProgressEndpoint = (courseId: string, asOf?: string) => withAsOf(`/student/courses/${courseId}/progress`, asOf)

export function approveIntervention(courseId: string, insightId: string, asOf: string | undefined, csrf: string) {
  return apiJson<Intervention>('/analytics/interventions', {
    method: 'POST', headers: { 'X-CSRF-Token': csrf },
    body: JSON.stringify({ course_id: courseId, insight_id: insightId, as_of: asOf ?? null }),
  })
}

export const percent = (value: number | null | undefined) => value === null || value === undefined ? '—' : Math.round(value * 100) + '%'
export const levelLabels: Record<Level, string> = {
  strong: 'Strong', developing: 'Developing', weak: 'Weak', not_assessed: 'Not assessed', suppressed: 'Hidden (small group)',
}
export const levelTone: Record<Level, string> = {
  strong: 'good', developing: 'watch', weak: 'urgent', not_assessed: 'neutral', suppressed: 'neutral',
}
