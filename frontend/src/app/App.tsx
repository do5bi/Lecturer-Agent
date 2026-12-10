import { useEffect } from 'react'
import { useSession } from './session'
import { LecturerWorkspace } from '../features/lecturer/LecturerWorkspace'
import { LecturerSignIn } from '../features/lecturer/LecturerSignIn'
import { selectRoute, useWorkspacePath } from '../features/lecturer/routes'
import { useAppearance } from '../features/lecturer/useLecturerSettings'
import { StudentWorkspace } from '../features/student/StudentWorkspace'

export function App() {
  const auth = useSession()
  const path = useWorkspacePath()
  const isStudentPath = path === '/student' || path.startsWith('/student/')
  const role = auth.session?.user.role
  useAppearance('system', !role)

  useEffect(() => {
    if (role === 'student' && !isStudentPath) selectRoute('/student')
    if (role === 'lecturer' && isStudentPath) selectRoute('/lecturer')
  }, [role, isStudentPath])

  if (!auth.session || auth.loading) {
    return <LecturerSignIn signIn={auth.signIn} loading={auth.loading} notice={auth.sessionNotice || auth.sessionError}
      retry={auth.sessionNotice ? undefined : auth.retry} />
  }

  if (auth.session.user.role === 'student') {
    return <StudentWorkspace key={auth.session.user.id} session={auth.session} signOut={auth.signOut} />
  }
  return <LecturerWorkspace key={auth.session.user.id} session={auth.session} signOut={auth.signOut} onProfile={auth.updateProfile}
    onPasswordChanged={auth.passwordChanged} />
}
