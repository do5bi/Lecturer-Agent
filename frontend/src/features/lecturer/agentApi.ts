import { apiJson } from '../../app/api'

export const agentPath = '/lecturer/agent'
export type Conversation = { id: string; title: string; course_id: string; created_at: string; updated_at: string }
export type Evidence = {
  id: string; kind: 'course' | 'topic' | 'objective' | 'roster' | 'student' | 'mission' | 'policy' | 'document'
  title: string; excerpt: string | null; location: string | null; href: string; material_id: string | null; file_type: string | null
}
export type AgentAnswer = {
  mode: 'evidence' | 'demo' | 'model' | 'provider_unavailable'
  message: string; evidence: Evidence[]; cited_ids: string[]; limitations: string[]
  insufficient_evidence?: boolean; failure_code?: string | null
}
export type Turn = { id: string; question: string; created_at: string; answer: AgentAnswer; include_materials: boolean; conversation_title?: string | null }
export type AgentThread = Conversation & { turns: Turn[]; before: number | null }
export type AgentDirectory = { conversations: Conversation[]; provider: 'evidence' | 'demo' | 'model'; next_offset: number | null }

export function agentFor(courseId: string, conversation?: string) {
  const params = new URLSearchParams({ course_id: courseId })
  if (conversation) params.set('conversation', conversation)
  return agentPath + '?' + params
}

export type ProviderStatus = { provider: 'evidence' | 'mock' | 'ollama' | 'model'; state: string; model: string | null; detail: string | null }
export const providerEndpoint = (courseId: string) => '/lecturer-agent/courses/' + courseId + '/status'

export const conversationsEndpoint = (courseId: string) => '/lecturer-agent/courses/' + courseId + '/conversations'

export function agentMutation<T>(path: string, csrf: string, method: 'POST' | 'PATCH' | 'DELETE', body?: object, signal?: AbortSignal) {
  return apiJson<T>(path, { method, signal, headers: { 'X-CSRF-Token': csrf }, body: body ? JSON.stringify(body) : undefined })
}
