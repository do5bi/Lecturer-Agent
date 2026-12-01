import { apiJson } from '../../app/api'

export const settingsPath = '/lecturer/settings'
export const notificationsPath = '/lecturer/notifications'
const base = '/lecturer-workspace'

export type Appearance = 'light' | 'dark' | 'system'
export type Category = 'recommendations' | 'mission_deadlines' | 'course_activity'
export type Preferences = Record<Category, boolean> & { appearance: Appearance; sounds: boolean }
export type Notice = {
  id: string; course_id: string; course_code: string; category: Category; title: string
  href: string; created_at: string; read_at: string | null
}
export type NoticePage = { items: Notice[]; unread: number; total: number }
export const categoryLabels: Record<Category, string> = {
  recommendations: 'Teaching recommendations',
  mission_deadlines: 'Mission deadlines',
  course_activity: 'Course activity',
}

export function writeWorkspace<T>(path: string, csrf: string, method: 'POST' | 'PATCH', body?: object, signal?: AbortSignal) {
  return apiJson<T>(base + path, {
    method, headers: { 'X-CSRF-Token': csrf }, body: body ? JSON.stringify(body) : undefined, signal,
  })
}

export function getPreferences(signal: AbortSignal) {
  return apiJson<Preferences>(base + '/preferences', { signal })
}

export function getNotifications(query: URLSearchParams, signal?: AbortSignal) {
  return apiJson<NoticePage>(base + '/notifications?' + query, { signal })
}
