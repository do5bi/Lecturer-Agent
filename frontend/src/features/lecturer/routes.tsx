import type { ComponentProps, MouseEvent } from 'react'
import { useSyncExternalStore } from 'react'
import { Activity, Bell, BookOpen, ClipboardList, FileText, LayoutGrid, Plus, Settings, ShieldCheck, Sparkles, Upload, Users, WandSparkles, type LucideIcon } from 'lucide-react'

type Destination = {
  label: string
  href: string
  icon: LucideIcon
  phase?: number
  description?: string
}

export const overviewPath = '/lecturer'
export const navigation: { label: string, items: Destination[] }[] = [
  { label: 'Workspace', items: [
    { label: 'Overview', href: overviewPath, icon: LayoutGrid },
    { label: 'My Courses', href: '/lecturer/courses', icon: BookOpen, description: 'Manage course details, topics, and learning objectives.' },
    { label: 'Learning Materials', href: '/lecturer/materials', icon: FileText, description: 'Find and organize files for your courses.' },
    { label: 'Students', href: '/lecturer/students', icon: Users, description: 'Manage course enrollments and open student profiles.' },
  ] },
  { label: 'Learning management', items: [
    { label: 'Learning Missions', href: '/lecturer/missions', icon: ClipboardList, description: 'Draft, publish, and archive learning missions.' },
    { label: 'Academic Policies', href: '/lecturer/policies', icon: ShieldCheck, description: 'Set course rules for AI assistance and academic integrity.' },
  ] },
  { label: 'Intelligence', items: [
    { label: 'Lecturer Agent', href: '/lecturer/agent', icon: Sparkles, description: 'Ask course questions and trace answers to their sources.' },
    { label: 'AI Recommendations', href: '/lecturer/recommendations', icon: WandSparkles, description: 'Review course recommendations and their supporting evidence.' },
    { label: 'Learning Analytics', href: '/lecturer/analytics', icon: Activity, description: 'Monitor estimated mastery, root causes, and intervention impact.' },
  ] },
]

const topbarDestinations: Destination[] = [
  { label: 'Notifications', href: '/lecturer/notifications', icon: Bell, description: 'Notification history for the lecturer workspace.' },
  { label: 'Settings', href: '/lecturer/settings', icon: Settings, description: 'Manage your profile, appearance, notification preferences, and password.' },
]

const coursePaths = new Set([overviewPath, '/lecturer/recommendations', '/lecturer/agent',
  '/lecturer/policies', '/lecturer/materials', '/lecturer/students', '/lecturer/missions', '/lecturer/analytics'])

export const isCoursePath = (path: string) => coursePaths.has(path)

export function courseLocation(path: string, courseId?: string) {
  return courseId && isCoursePath(path) ? path + '?' + new URLSearchParams({ course_id: courseId }) : path
}

export const quickActions: Destination[] = [
  { label: 'Create a course', href: '/lecturer/courses/new', icon: Plus, description: 'Create a course and set its learning objectives.' },
  { label: 'Upload materials', href: '/lecturer/materials/upload', icon: Upload, description: 'Add a file to the course materials library.' },
  { label: 'Create a mission', href: '/lecturer/missions/new', icon: ClipboardList, description: 'Prepare a learning mission for lecturer review and publication.' },
  { label: 'View students', href: '/lecturer/students', icon: Users },
  { label: 'Open Lecturer Agent', href: '/lecturer/agent', icon: Sparkles },
]

export const destinations: Destination[] = [...navigation.flatMap(group => group.items), ...topbarDestinations, ...quickActions.slice(0, 3)]

function subscribe(listener: () => void) {
  window.addEventListener('popstate', listener)
  return () => window.removeEventListener('popstate', listener)
}

export function useWorkspacePath() {
  const pathname = useSyncExternalStore(subscribe, () => window.location.pathname)
  return pathname.replace(/\/+$/, '') || overviewPath
}

export function useWorkspaceQuery() {
  const search = useSyncExternalStore(subscribe, () => window.location.search)
  return new URLSearchParams(search)
}

export function updateWorkspaceQuery(changes: Record<string, string>, replace = false) {
  const url = new URL(window.location.href)
  const previous = url.search
  for (const [key, value] of Object.entries(changes)) {
    if (value) url.searchParams.set(key, value)
    else url.searchParams.delete(key)
  }
  if (url.search === previous) return
  if (replace) window.history.replaceState(window.history.state, '', url)
  else window.history.pushState(null, '', url)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function selectRoute(path: string) {
  const { pathname, search, hash } = window.location
  const currentPath = pathname.replace(/\/+$/, '') || overviewPath
  if (path === currentPath) document.getElementById('workspace-main')?.scrollTo(0, 0)
  if (path === pathname + search + hash) return
  window.history.pushState(null, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function plainClick(event: MouseEvent<HTMLAnchorElement>) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
}

export function WorkspaceLink({ href, onClick, ...props }: ComponentProps<'a'> & { href: string }) {
  return <a {...props} href={href} onClick={event => {
    if (!plainClick(event)) return
    onClick?.(event)
    if (event.defaultPrevented) return
    event.preventDefault()
    selectRoute(href)
  }} />
}
