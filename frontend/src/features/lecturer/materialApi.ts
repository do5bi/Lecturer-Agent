import { apiJson } from '../../app/api'

export const materialsPath = '/lecturer/materials'
export const materialTypes = ['pdf', 'ppt', 'pptx', 'doc', 'docx'] as const
export type MaterialType = typeof materialTypes[number]

export type Material = {
  id: string
  title: string
  description: string
  course_id: string
  course_name: string
  course_code: string
  topic_id: string | null
  topic_title: string | null
  topic_week: number | null
  original_filename: string
  file_type: MaterialType
  mime_type: string
  size_bytes: number
  uploaded_at: string
  student_visible: boolean
  agent_use: boolean
}

export function materialsFor(courseId: string, topicId?: string) {
  const params = new URLSearchParams({ course_id: courseId })
  if (topicId) params.set('topic_id', topicId)
  return materialsPath + '?' + params
}

export function materialFile(id: string, preview = false) {
  return `/api/v1/materials/${id}/file${preview ? '?preview=true' : ''}`
}

export function saveMaterial(csrf: string, form: FormData, id?: string) {
  return apiJson<Material>(id ? '/materials/' + id : '/materials', {
    method: id ? 'PUT' : 'POST', headers: { 'X-CSRF-Token': csrf }, body: form,
  })
}

export function deleteMaterial(csrf: string, id: string) {
  return apiJson<void>('/materials/' + id, { method: 'DELETE', headers: { 'X-CSRF-Token': csrf } })
}

export function fileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  const units = bytes < 1024 * 1024 ? 'KB' : 'MB'
  const divisor = units === 'KB' ? 1024 : 1024 * 1024
  return `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(bytes / divisor)} ${units}`
}
