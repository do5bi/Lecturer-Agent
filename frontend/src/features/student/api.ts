import { apiJson } from '../../app/api'
import type { MaterialType } from '../lecturer/materialApi'

export type Course = {
  id: string
  code: string
  name: string
  description: string
  semester: string
  academic_year: string
}

export type Topic = { id: string; title: string; week: number; content: string }
export type Material = {
  id: string
  topic_id: string | null
  title: string
  description: string
  file_type: MaterialType
  original_filename: string
  size_bytes: number
  uploaded_at: string
}
export type CourseDetail = Course & {
  revision_assistance: 'full_assistance' | 'guided_hints' | 'conceptual_guidance' | 'disabled'
  topics: Topic[]
  objectives: string[]
  materials: Material[]
}

export type Mission = {
  id: string
  course_id: string
  title: string
  description: string
  instructions: string
  due_at: string
  objectives: string[]
  state: 'assigned' | 'in_progress' | 'completed' | 'cancelled'
  published_at: string
  started_at: string | null
  completed_at: string | null
  cancelled_at: string | null
}
export type MissionDetail = Mission & { materials: Material[]; submission: string | null }

export type Question = { id: string; prompt: string; options: string[] }
export type Quiz = { id: string; title: string; instructions: string; questions: Question[]; provenance: 'demo' }
export type Attempt = {
  id: string
  quiz_id: string
  score: number
  total: number
  submitted_at: string
  provenance: 'demo'
  feedback: { question: Question; selected: number; correct: number; explanation: string }[]
}
export type Dashboard = {
  courses: Course[]
  missions: Mission[]
  upcoming_missions: Mission[]
  recent_materials: [string, Material][]
  pending: number
  completed: number
  practice_attempts: number
}

export const coursePath = (courseId: string) => '/student/courses/' + encodeURIComponent(courseId)
export const missionPath = (item: Mission) => coursePath(item.course_id) + '/missions/' + item.id
export const materialFile = (courseId: string, id: string, preview = false) =>
  '/api/v1' + coursePath(courseId) + '/materials/' + id + '/file' + (preview ? '?preview=true' : '')

export const formatDate = (date: string) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(date))

export function writeStudent<T>(path: string, csrf: string, method: 'POST' | 'PUT' | 'DELETE', body?: object) {
  return apiJson<T>(path, {
    method, headers: { 'X-CSRF-Token': csrf }, body: body === undefined ? undefined : JSON.stringify(body),
  })
}
