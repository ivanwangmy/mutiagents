import { useEffect, useState } from 'react'
import { LearningInsightsPanel } from '../components/learning/LearningInsightsPanel'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Card, CardContent } from '../components/ui/card'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { CourseMember, CourseSummary } from '../types/user'

export function CourseInsightsPage({ courseId }: { courseId: string }) {
  const user = useAuth((state) => state.user)
  const [course, setCourse] = useState<CourseSummary | null>(null)
  const [members, setMembers] = useState<CourseMember[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([api.getCourse(courseId), api.listMembers(courseId)])
      .then(([detail, list]) => {
        if (cancelled) return
        setCourse(detail)
        setMembers(list)
        setError(null)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '学情加载失败')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [courseId])

  const isOwner = !!course && !!user && course.teacher_id === user.id

  return (
    <WorkspaceShell
      title={course ? `学情 · ${course.name}` : '课程学情'}
      description="客观测评、对话困难与学生自述分开统计；无数据时如实说明不足"
    >
      {error ? (
        <div className="mb-4 rounded-lg border border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">
          {error}
        </div>
      ) : null}

      {loading ? (
        <p className="text-sm text-muted-foreground">加载中…</p>
      ) : course && isOwner ? (
        <LearningInsightsPanel course={course} members={members} isOwner />
      ) : course ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            班级学情仅课程负责人可用。
          </CardContent>
        </Card>
      ) : null}
    </WorkspaceShell>
  )
}
