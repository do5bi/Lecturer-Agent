import { apiJson } from '../../app/api'
import { agentFor, type AgentAnswer, type Evidence } from './agentApi'

export const recommendationsPath = '/lecturer/recommendations'
export type ReviewStatus = 'pending' | 'accepted' | 'dismissed' | 'resolved'
export type ReviewAction = 'accept' | 'dismiss' | 'reopen'
export type Priority = 'high' | 'medium' | 'low'
export const priorityLabels: Record<Priority, string> = { high: 'High priority', medium: 'Medium priority', low: 'Low priority' }
export type Category = 'planning' | 'materials' | 'missions' | 'policies' | 'enrollments' | 'strategy'

export type Recommendation = {
  id: string; course_id: string; rule_id: string; category: Category
  priority: Priority; origin: 'evidence' | 'teaching_suggestion'
  title: string; description: string; action: string; href: string
  evidence: Evidence[]; status: ReviewStatus; revision: number; current: boolean
  created_at: string; updated_at: string; resolved_at: string | null; analysis: AgentAnswer | null
  history: { status: ReviewStatus; at: string }[]
}
export type RecommendationDirectory = {
  course_id: string; course_status: 'active' | 'archived'; analytics_available: false
  evaluated_at: string; recommendations: Recommendation[]
}
type RecommendationAnalysis = { origin: 'ai_suggestion'; result: AgentAnswer; reused: boolean }

export function recommendationsFor(courseId: string, recommendationId?: string) {
  const query = new URLSearchParams({ course_id: courseId })
  if (recommendationId) query.set('recommendation', recommendationId)
  return recommendationsPath + '?' + query
}

export const recommendationForAgent = (item: Recommendation) =>
  agentFor(item.course_id) + '&' + new URLSearchParams({ recommendation: item.id })

export const recommendationEndpoint = (courseId: string) => '/courses/' + encodeURIComponent(courseId) + '/recommendations'

export function refreshRecommendations(courseId: string, csrf: string, signal?: AbortSignal) {
  return apiJson<RecommendationDirectory>(recommendationEndpoint(courseId) + '/refresh',
    { method: 'POST', headers: { 'X-CSRF-Token': csrf }, signal })
}

export function reviewRecommendation(item: Recommendation, action: ReviewAction, csrf: string) {
  return apiJson<Recommendation>(recommendationEndpoint(item.course_id) + '/' + item.id,
    { method: 'PATCH', headers: { 'X-CSRF-Token': csrf }, body: JSON.stringify({ action, revision: item.revision }) })
}

export function analyzeRecommendation(item: Recommendation, csrf: string, signal: AbortSignal) {
  return apiJson<RecommendationAnalysis>(recommendationEndpoint(item.course_id) + '/' + item.id + '/analysis',
    { method: 'POST', headers: { 'X-CSRF-Token': csrf }, signal })
}
