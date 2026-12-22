import { apiJson } from '../../app/api'

export type Status = { state: 'active' | 'inactive' | 'unprovisioned' }
export type Conversation = { id: string; title: string; context_id: string | null }
export type Turn = {
  id: number
  question: string
  reply: { answer: string; provenance: string; insufficient_evidence: boolean } | null
  knowledge_basis: "course_sources" | "general_knowledge" | "mixed" | "guidance" | null
  citations: { id: string; title: string; location: string | null }[]
  // A practice question offered after this message only. It is never stored with the turn.
  check?: CheckQuestion | null
}
export type CheckQuestion = { question_id: string; prompt: string; options: string[] }
export type Preferences = {
  study_style: 'examples' | 'concise' | 'step_by_step' | null
  collect_memory: boolean
  share_lecturer: boolean
  share_analytics: boolean
}
export type Memory = {
  observations: { id: number; objective_id: string; outcome: string; observed_at: string; provenance: string }[]
  misconceptions: { code: string; objective_id: string; state: string; provenance: "demo" | "live"; practice_plan_id: number | null }[]
  next_before: number | null
}
export type Plan = {
  id: number
  items: { objective_id: string; objective: string; difficulty: string; activity: string; activity_basis: "ai_assisted" | "standard"; material_titles: string[]; provenance: "demo" | "live" | null }[]
}

export function studentAgentApi(courseId: string, csrf: string) {
  const base = `/student/courses/${encodeURIComponent(courseId)}/agent`
  const read = <T>(path: string, signal?: AbortSignal) => apiJson<T>(base + path, { signal })
  const write = <T>(path: string, method: string, body?: unknown) => apiJson<T>(base + path, {
    method, headers: { 'X-CSRF-Token': csrf }, body: body === undefined ? undefined : JSON.stringify(body),
  })
  return {
    status: (signal?: AbortSignal) => read<Status>('', signal),
    provision: () => write<Status>('', 'PUT'),
    conversations: (after?: string, signal?: AbortSignal) =>
      read<{ items: Conversation[]; next_after: string | null }>(`/conversations${after ? `?after=${after}` : ''}`, signal),
    create: (title: string, contextId: string | null) =>
      write<Conversation>('/conversations', 'POST', { title, context_id: contextId }),
    turns: (id: string, before?: number) =>
      read<{ items: Turn[]; next_before: number | null }>(`/conversations/${id}${before ? `?before=${before}` : ''}`),
    send: (id: string, requestId: string, message: string) =>
      write<Turn>(`/conversations/${id}/messages`, 'POST', { request_id: requestId, message }),
    citation: (conversation: string, turn: number, source: string) =>
      read<{ excerpt: string }>(`/conversations/${conversation}/turns/${turn}/citations/${encodeURIComponent(source)}`),
    remove: (id: string) => write<void>(`/conversations/${id}`, 'DELETE'),
    preferences: (signal?: AbortSignal) => read<Preferences>('/preferences', signal),
    savePreferences: (value: Preferences) => write<Preferences>('/preferences', 'PUT', value),
    memory: (before?: number, signal?: AbortSignal) => read<Memory>(`/memory${before ? `?before=${before}` : ''}`, signal),
    erase: (id: number) => write<void>(`/memory/${id}`, 'DELETE'),
    plans: (contextId: string | null, signal?: AbortSignal) => read<Plan[]>(`/plans${contextId ? `?context_id=${contextId}` : ''}`, signal),
    plan: (contextId: string | null) => write<Plan>('/plans', 'POST', { context_id: contextId }),
  }
}

export type AgentApi = ReturnType<typeof studentAgentApi>
