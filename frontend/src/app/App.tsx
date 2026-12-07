import { StudentAgentPage } from '../features/ai-agent/StudentAgentPage'
import { LecturerWorkspace } from '../features/lecturer/LecturerWorkspace'

export function App() {
  const agent = /^\/student\/courses\/([a-f0-9-]{36})\/agent\/?$/i.exec(window.location.pathname)
  if (agent) return <StudentAgentPage courseId={agent[1]} />
  return <LecturerWorkspace />
}
