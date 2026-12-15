import { useEffect } from 'react'
import { Button } from './components/ui/button'
import { WorkspaceShell } from './components/workspace/WorkspaceShell'
import { ClassroomSessionPage } from './pages/ClassroomSessionPage'
import { DiscussionsPage } from './pages/DiscussionsPage'
import {
  matchCourseId,
  matchDesignRoute,
  matchInsightsRoute,
  matchLearningRoute,
  matchPresentationRoute,
  matchSessionRoute,
  navigate,
  usePathname,
} from './lib/router'
import { AdminWorkspace } from './pages/AdminWorkspace'
import { AgentsPage } from './pages/AgentsPage'
import { ClassroomHubPage } from './pages/ClassroomHubPage'
import { CourseDesignPage } from './pages/CourseDesignPage'
import { CourseDetailPage } from './pages/CourseDetailPage'
import { CourseInsightsPage } from './pages/CourseInsightsPage'
import { CoursesPage } from './pages/CoursesPage'
import { LoginPage } from './pages/LoginPage'
import { StudentLearningPage } from './pages/StudentLearningPage'
import { PasswordGatePage } from './pages/PasswordGatePage'
import { PresentationReaderPage } from './pages/PresentationReaderPage'
import { ProfilePage } from './pages/ProfilePage'
import { RegisterPage } from './pages/RegisterPage'
import { StudentWorkspace } from './pages/StudentWorkspace'
import { TeacherWorkspace } from './pages/TeacherWorkspace'
import { useAuth } from './store/auth'

export default function App() {
  const user = useAuth((state) => state.user)
  const initialized = useAuth((state) => state.initialized)
  const bootstrap = useAuth((state) => state.bootstrap)
  const pathname = usePathname()

  useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  if (!initialized) {
    return (
      <div className="flex h-dvh items-center justify-center text-sm text-muted-foreground">
        正在加载…
      </div>
    )
  }

  if (!user) {
    return pathname === '/register' ? <RegisterPage /> : <LoginPage />
  }

  if (user.must_change_password) {
    return <PasswordGatePage />
  }

  const presentationRoute = matchPresentationRoute(pathname)
  if (presentationRoute) {
    return (
      <PresentationReaderPage
        key={`${presentationRoute.courseId}:${presentationRoute.presentationId}`}
        courseId={presentationRoute.courseId}
        presentationId={presentationRoute.presentationId}
      />
    )
  }

  const sessionRoute = matchSessionRoute(pathname)
  if (sessionRoute) {
    return (
      <ClassroomSessionPage
        key={`${sessionRoute.courseId}:${sessionRoute.sessionId}`}
        courseId={sessionRoute.courseId}
        sessionId={sessionRoute.sessionId}
      />
    )
  }

  const designRoute = matchDesignRoute(pathname)
  if (designRoute) {
    return <CourseDesignPage key={designRoute.courseId} courseId={designRoute.courseId} />
  }

  const insightsRoute = matchInsightsRoute(pathname)
  if (insightsRoute) {
    return <CourseInsightsPage key={insightsRoute.courseId} courseId={insightsRoute.courseId} />
  }

  if (matchLearningRoute(pathname) && user.role === 'student') {
    return <StudentLearningPage />
  }

  const courseId = matchCourseId(pathname)
  if (courseId) return <CourseDetailPage courseId={courseId} />
  if (pathname === '/courses') return <CoursesPage />
  if (pathname === '/discussions') return <DiscussionsPage />
  if (pathname === '/classroom') return <ClassroomHubPage />
  if (pathname === '/agents') return <AgentsPage />
  if (pathname === '/profile') return <ProfilePage />

  if (user.role === 'platform_admin') {
    return <AdminWorkspace />
  }

  if (pathname === '/admin') {
    return (
      <WorkspaceShell title="无权访问" description="该页面仅平台管理员可用">
        <div className="rounded-xl border border-border bg-card px-6 py-10 text-center">
          <p className="text-sm font-medium text-foreground">当前账号没有管理权限</p>
          <p className="mx-auto mt-2 max-w-md text-xs leading-6 text-muted-foreground">
            管理后台用于维护学校、专业、培养方案与知识资料。如需协助，请联系平台管理员分配权限。
          </p>
          <Button
            variant="outline"
            size="sm"
            className="mt-4"
            onClick={() => navigate('/')}
          >
            返回首页
          </Button>
        </div>
      </WorkspaceShell>
    )
  }

  return user.role === 'teacher' ? <TeacherWorkspace /> : <StudentWorkspace />
}
