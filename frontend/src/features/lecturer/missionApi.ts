import { apiJson } from '../../app/api'
import type { LearningObjective } from './courseApi'

export const missionsPath = '/lecturer/missions'
export const missionStatuses = ['draft', 'published', 'archived'] as const
export type MissionStatus = typeof missionStatuses[number]
export const missionLabels: Record<MissionStatus, string> = { draft: 'Draft', published: 'Published', archived: 'Archived' }
export type MissionAction = 'publish' | 'archive' | 'restore'

export type MissionSummary = {
  id: string
  course_id: string
  course_name: string
  course_code: string
  course_status: 'active' | 'archived'
  topic_id: string | null
  topic_title: string | null
  title: string
  status: MissionStatus
  due_at: string | null
  published_at: string | null
  created_at: string
  updated_at: string
  archived_at: string | null
}

export type MissionDetail = MissionSummary & {
  description: string
  instructions: string
  objectives: LearningObjective[]
}
export type MissionInput = {
  course_id: string
  topic_id: string | null
  title: string
  description: string
  instructions: string
  objective_ids: string[]
  due_at: string | null
}

export const missionPath = (id: string) => missionsPath + '/' + id
export function missionsFor(courseId: string, status?: MissionStatus) {
  const query = new URLSearchParams({ course_id: courseId })
  if (status) query.set('status', status)
  return missionsPath + '?' + query
}
export const missionCreatePath = (courseId?: string) => missionsPath + '/new' + (courseId ? '?' + new URLSearchParams({ course_id: courseId }) : '')

export function saveMission(input: MissionInput, csrf: string, id?: string) {
  return apiJson<MissionDetail>(id ? '/missions/' + id : '/missions', {
    method: id ? 'PUT' : 'POST', headers: { 'X-CSRF-Token': csrf }, body: JSON.stringify(input),
  })
}

export function changeMission(id: string, action: MissionAction, csrf: string) {
  return apiJson<MissionDetail>('/missions/' + id + '/' + action, { method: 'POST', headers: { 'X-CSRF-Token': csrf } })
}

export type StudentMissionState = 'assigned' | 'in_progress' | 'completed' | 'cancelled'
export const studentMissionLabels: Record<StudentMissionState, string> = {
  assigned: 'Not started', in_progress: 'In progress', completed: 'Completed', cancelled: 'Cancelled',
}
export type MissionProgress = {
  counts: Record<StudentMissionState, number>
  students: { student: string; status: StudentMissionState; updated_at: string }[]
}
