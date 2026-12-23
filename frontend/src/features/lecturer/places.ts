import { Archive, Bell, CalendarDays, ClipboardList, FileText, LayoutGrid, ListChecks, Pencil, Plus, Settings, Upload, UserPlus, UserRound, Users } from 'lucide-react'
import type { BarOption, BarPlace } from '../../app/shell/UpperBar'
import { coursePath, coursesPath } from './CourseForms'
import { enrollPath, studentsPath } from './enrollmentApi'
import { materialsPath } from './materialApi'
import { missionPath, missionsPath } from './missionApi'
import { activityLabels, policiesFor, policiesPath, type Activity } from './policyApi'
import { courseLocation, navigation, overviewPath } from './routes'
import { notificationsPath, settingsPath } from './workspaceApi'

// The options share one line, so the long names get a short form. The full name stays as the accessible name.
const shortLabels: Record<string, string> = {
  'My Courses': 'Courses', 'Learning Materials': 'Materials', 'Learning Missions': 'Missions', 'Academic Policies': 'Policies',
  'Lecturer Agent': 'Agent', 'AI Recommendations': 'Recommendations', 'Learning Analytics': 'Analytics',
}
const shortActivities: Record<Activity, string> = {
  lecture_revision: 'Revision', individual_assignments: 'Assignments', group_projects: 'Projects', practice_quizzes: 'Practice quizzes',
  official_quizzes: 'Official quizzes', midterm_examinations: 'Midterm', final_examinations: 'Final', post_assessment_review: 'Review',
}
const uuid = '[\\da-f-]{36}'

/** The options of the upper bar for what the lecturer has open. Opening something replaces the options with its own. */
export function lecturerPlace(path: string, query: URLSearchParams, courseId: string | undefined, editable: (id: string) => boolean): BarPlace {
  const course = new RegExp(`^/lecturer/courses/(${uuid})(/edit)?$`).exec(path)
  if (course) {
    const base = coursePath(course[1]), view = course[2] ? 'edit' : query.get('view') ?? ''
    const known = ['topics', 'objectives', 'students', 'edit'].includes(view)
    const options: BarOption[] = [
      { href: base, label: 'Overview', icon: LayoutGrid, active: !known },
      { href: base + '?view=topics', label: 'Weekly topics', icon: CalendarDays, active: view === 'topics' },
      { href: base + '?view=objectives', label: 'Learning objectives', icon: ListChecks, active: view === 'objectives' },
      { href: base + '?view=students', label: 'Students', icon: Users, active: view === 'students' },
    ]
    if (view === 'edit' || editable(course[1])) options.push({ href: base + '/edit', label: 'Edit course', icon: Pencil, active: view === 'edit' })
    return { key: 'course ' + course[1], label: 'This course', depth: 1, back: { href: coursesPath, label: 'Courses' }, options }
  }
  if (path === coursesPath + '/archived' || path === coursesPath + '/new') return {
    key: 'courses', label: 'My courses', depth: 1, back: { href: coursesPath, label: 'Courses' }, options: [
      { href: coursesPath + '/new', label: 'Create a course', icon: Plus, active: path.endsWith('/new') },
      { href: coursesPath + '/archived', label: 'Archived courses', icon: Archive, active: path.endsWith('/archived') },
    ],
  }

  const mission = new RegExp(`^/lecturer/missions/(${uuid})(/edit)?$`).exec(path)
  if (mission || path === missionsPath + '/new') {
    const create = { href: missionsPath + '/new', label: 'Create a mission', icon: Plus, active: !mission }
    return {
      key: 'mission ' + (mission?.[1] ?? 'new'), label: 'This mission', depth: 1, back: { href: missionsPath, label: 'Missions' }, options: mission ? [
        { href: missionPath(mission[1]), label: 'Mission details', icon: ClipboardList, active: !mission[2] },
        { href: missionPath(mission[1]) + '/edit', label: 'Edit mission', icon: Pencil, active: !!mission[2] },
        create,
      ] : [create],
    }
  }

  const material = new RegExp(`^/lecturer/materials/(${uuid})/edit$`).exec(path)
  if (material || path === materialsPath + '/upload') {
    const upload = { href: materialsPath + '/upload', label: 'Upload material', icon: Upload, active: !material }
    return {
      key: 'material ' + (material?.[1] ?? 'new'), label: 'This material', depth: 1, back: { href: materialsPath, label: 'Materials' },
      options: material ? [{ href: path, label: 'Edit material', icon: FileText, active: true }, upload] : [upload],
    }
  }

  const student = new RegExp(`^/lecturer/students/(${uuid})$`).exec(path)
  if (student || path === enrollPath) {
    const enroll = { href: enrollPath, label: 'Enroll student', icon: UserPlus, active: !student }
    return {
      key: 'student ' + (student?.[1] ?? 'new'), label: 'This student', depth: 1, back: { href: studentsPath, label: 'Students' },
      options: student ? [{ href: path, label: 'Student profile', icon: UserRound, active: true }, enroll] : [enroll],
    }
  }

  const activity = path === policiesPath ? query.get('activity') : null
  if (activity && courseId && Object.hasOwn(activityLabels, activity)) return {
    key: 'policy', label: 'Academic policies of this course', depth: 1, back: { href: policiesFor(courseId), label: 'Policies' },
    options: (Object.keys(activityLabels) as Activity[]).map(key => ({
      href: policiesFor(courseId, key), label: shortActivities[key], name: activityLabels[key], icon: ListChecks, active: key === activity,
    })),
  }

  if (path === settingsPath || path === notificationsPath) return {
    key: 'account', label: 'Your account', depth: 1, back: { href: courseLocation(overviewPath, courseId), label: 'Overview' }, options: [
      { href: settingsPath, label: 'Settings', icon: Settings, active: path === settingsPath },
      { href: notificationsPath, label: 'Notifications', icon: Bell, active: path === notificationsPath },
    ],
  }

  return {
    key: 'main', label: 'Lecturer navigation', depth: 0,
    options: navigation.flatMap(group => group.items).map(item => ({
      href: courseLocation(item.href, courseId), label: shortLabels[item.label] ?? item.label, name: shortLabels[item.label] && item.label,
      icon: item.icon, active: path === item.href,
    })),
  }
}
