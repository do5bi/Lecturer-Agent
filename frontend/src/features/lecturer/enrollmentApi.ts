import { apiJson } from '../../app/api'

export const studentsPath = '/lecturer/students'
export const enrollPath = studentsPath + '/enroll'
export type EnrollmentStatus = 'active' | 'removed'
export type StudentIdentity = { id: string; display_name: string; email: string }

export type Enrollment = {
  id: string
  student: StudentIdentity
  course_id: string
  course_name: string
  course_code: string
  course_status: 'active' | 'archived'
  status: EnrollmentStatus
  enrolled_at: string
  updated_at: string
  removed_at: string | null
}

export type StudentProfileData = Enrollment & {
  objectives: { id: string; text: string }[]
  history: { id: number; action: 'enrolled' | 'removed' | 'restored'; occurred_at: string }[]
}
export type Candidate = { student: StudentIdentity; enrollment_id: string | null; enrollment_status: EnrollmentStatus | null }

export function studentsFor(courseId: string) {
  return studentsPath + '?' + new URLSearchParams({ course_id: courseId })
}
export function enrollFor(courseId: string) {
  return enrollPath + '?' + new URLSearchParams({ course_id: courseId })
}
export function profilePath(id: string) {
  return `${studentsPath}/${id}`
}
export function enrollmentRequest<T>(path: string, csrf: string, body?: object) {
  return apiJson<T>('/enrollments' + path, {
    method: 'POST', headers: { 'X-CSRF-Token': csrf }, body: body ? JSON.stringify(body) : undefined,
  })
}
