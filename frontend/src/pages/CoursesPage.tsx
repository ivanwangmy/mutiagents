import { useEffect, useState } from 'react'
import { ArrowRight, BookOpen, Plus, Users } from 'lucide-react'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { CreateCourseDialog } from '../components/course/CreateCourseDialog'
import { JoinCourseBar } from '../components/course/JoinCourseBar'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { CourseSummary } from '../types/user'

export function CoursesPage() {
  const user = useAuth((state) => state.user)
  const isTeacher = user?.role === 'teacher'
  const [courses, setCourses] = useState<CourseSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)

  const load = async () => {
    try {
      setCourses(await api.listCourses())
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '课程加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  return (
    <WorkspaceShell
      title="课程空间"
      description={
        isTeacher
          ? '管理课程成员与课件，并从课程中发起智播课堂和自由讨论'
          : '查看已加入的课程、课件与课程相关知识，课程是你参与课堂和讨论的上下文来源'
      }
      action={
        isTeacher ? (
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            新建课程
          </Button>
        ) : null
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      {!isTeacher ? <div className="mb-5">{<JoinCourseBar onJoined={load} />}</div> : null}

      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-block-title">我的课程</h2>
        <span className="text-meta">{courses.length} 门</span>
      </div>

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-[150px] rounded-lg border border-border" />
          ))}
        </div>
      ) : courses.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border bg-card/60">
          <EmptyState
            icon={<BookOpen className="h-4 w-4" />}
            title={isTeacher ? '还没有课程' : '还没有加入课程'}
            description={
              isTeacher
                ? '从培养方案中选择一门课程，创建本学期教学班后即可上传课件、开课。'
                : '向任课教师索取邀请码，在上方输入后即可加入课程。'
            }
            action={
              isTeacher ? (
                <Button size="sm" onClick={() => setCreateOpen(true)}>
                  创建第一门课程
                </Button>
              ) : null
            }
          />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {courses.map((course) => (
            <Card
              key={course.id}
              onClick={() => navigate(`/courses/${course.id}`)}
              className="group flex cursor-pointer flex-col p-4 transition-[border-color,box-shadow] hover:border-input hover:shadow-card-hover"
            >
              <div className="flex items-start justify-between gap-2">
                <h3 className="min-w-0 truncate text-section-title">{course.name}</h3>
                <Badge variant={course.status === 'active' ? 'success' : 'neutral'} className="shrink-0">
                  {course.status === 'active' ? '进行中' : '已归档'}
                </Badge>
              </div>
              <p className="mt-1 truncate text-caption">
                {isTeacher
                  ? `${course.class_name ?? '未设置班级'} · ${course.term}`
                  : `${course.teacher_name ?? '教师'} · ${course.class_name ?? '未设置班级'} · ${course.term}`}
              </p>

              <div className="mt-auto flex items-center justify-between border-t border-border/70 pt-3 text-[11px]">
                <span className="inline-flex items-center gap-1 text-muted-foreground">
                  <Users className="h-3 w-3" />
                  {course.member_count} 名成员
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-foreground/70 transition-colors group-hover:text-foreground">
                  进入课程
                  <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
                </span>
              </div>
            </Card>
          ))}
        </div>
      )}

      {isTeacher ? (
        <CreateCourseDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={load} />
      ) : null}
    </WorkspaceShell>
  )
}
