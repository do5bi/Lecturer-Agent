import { useEffect, useState } from 'react'
import { apiJson, errorMessage } from '../../app/api'

export const semesters = ['Semester 1', 'Semester 2', 'Summer'] as const
export type Semester = typeof semesters[number]
export type CourseStatus = 'active' | 'archived'

type RecordInfo = {
  id: string
  created_at: string
  updated_at: string
  archived_at: string | null
}

export type CourseInput = {
  name: string
  code: string
  description: string
  semester: Semester
  academic_year: string
}

export type Course = RecordInfo & CourseInput & { lecturer_id: string; status: CourseStatus }
export type TopicInput = { title: string; week: number; content: string }
export type ObjectiveInput = { text: string }
export type CourseTopic = RecordInfo & TopicInput & { course_id: string }
export type LearningObjective = RecordInfo & ObjectiveInput & { course_id: string }
export type CourseDetail = Course & { topics: CourseTopic[]; objectives: LearningObjective[] }

export function planCount(items: RecordInfo[], unit: string) {
  const count = items.filter(item => item.archived_at === null).length
  return `${count} ${unit}${count === 1 ? '' : 's'}`
}

type Resource<T> =
  | { state: 'loading' }
  | { state: 'error'; message: string }
  | { state: 'ready'; data: T }

export function useResource<T>(path: string | null, revision = 0): Resource<T> {
  const [response, setResponse] = useState<{ key: string; value: Resource<T> }>()
  const requestKey = path === null ? null : `${revision}:${path}`
  useEffect(() => {
    if (path === null || requestKey === null) return
    const request = new AbortController()
    void apiJson<T>(path, { signal: request.signal })
      .then(data => {
        if (!request.signal.aborted) setResponse({ key: requestKey, value: { state: 'ready', data } })
      })
      .catch(error => {
        if (!request.signal.aborted) setResponse({ key: requestKey, value: { state: 'error', message: errorMessage(error) } })
      })
    return () => request.abort()
  }, [path, requestKey])
  return response && response.key === requestKey ? response.value : { state: 'loading' }
}

export function courseMutation<T extends object, Result = Course>(
  path: string, csrf: string, method: 'POST' | 'PUT', input?: T,
) {
  return apiJson<Result>('/courses' + path, {
    method, headers: { 'X-CSRF-Token': csrf }, body: input ? JSON.stringify(input) : undefined,
  })
}
