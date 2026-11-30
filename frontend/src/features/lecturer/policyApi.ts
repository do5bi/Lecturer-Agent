import { apiJson } from '../../app/api'

export const policiesPath = '/lecturer/policies'
export const activityLabels = {
  lecture_revision: 'Lecture Revision',
  individual_assignments: 'Individual Assignments',
  group_projects: 'Group Projects',
  practice_quizzes: 'Practice Quizzes',
  official_quizzes: 'Official Quizzes',
  midterm_examinations: 'Midterm Examinations',
  final_examinations: 'Final Examinations',
  post_assessment_review: 'Post-Assessment Review',
}
export const assistance = {
  full_assistance: { label: 'Full Assistance', description: 'Provide comprehensive explanations and help.', tone: 'good' },
  guided_hints: { label: 'Guided Hints', description: 'Offer hints without completing the work.', tone: 'watch' },
  conceptual_guidance: { label: 'Conceptual Guidance', description: 'Explain the concepts without producing assessment answers.', tone: 'neutral' },
  disabled: { label: 'Disabled', description: 'AI assistance is not permitted.', tone: 'urgent' },
} as const

export type Activity = keyof typeof activityLabels
export type Assistance = keyof typeof assistance
export type Policy = {
  course_id: string
  activity: Activity
  protected_assessment: boolean
  recommended_level: Assistance | null
  configured_level: Assistance | null
  explanation: string
  instructions: string
  updated_at: string | null
  revision: number
  effective: {
    level: Assistance
    reason: 'configured' | 'recommended' | 'unconfigured' | 'protected_assessment' | 'archived_course'
  }
}

export type CoursePolicies = { course_id: string; course_status: 'active' | 'archived'; policies: Policy[] }
export type PolicyEdit = { level: Assistance; explanation: string; instructions: string }

export function policiesFor(courseId: string, activity?: Activity) {
  const query = new URLSearchParams({ course_id: courseId })
  if (activity) query.set('activity', activity)
  return policiesPath + '?' + query
}

export const policyEndpoint = (courseId: string) => '/academic-policies/' + courseId

export function savePolicy(policy: Policy, values: PolicyEdit, csrf: string) {
  return apiJson<Policy>(policyEndpoint(policy.course_id) + '/' + policy.activity, {
    method: 'PUT', headers: { 'X-CSRF-Token': csrf },
    body: JSON.stringify({ ...values, revision: policy.revision, confirmed: true }),
  })
}

export function restorePolicies(courseId: string, csrf: string) {
  return apiJson<CoursePolicies>(policyEndpoint(courseId) + '/restore-defaults', {
    method: 'POST', headers: { 'X-CSRF-Token': csrf }, body: JSON.stringify({ confirmed: true }),
  })
}
