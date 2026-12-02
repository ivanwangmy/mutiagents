import { useEffect, useState, type ReactNode } from 'react'
import { ArrowRight, BookOpen, MessagesSquare, Plus, Video } from 'lucide-react'
import { CreateCourseDialog } from '../components/course/CreateCourseDialog'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import type { ConversationSummary } from '../types/classroom'
import type { TeacherWorkspace as TeacherWorkspaceData } from '../types/teacher'

const COURSE_PREVIEW_LIMIT = 4

const COURSE_STATUS_LABELS: Record<string, string> = {
  active: '进行中',
  archived: '已归档',
  draft: '草稿',
}

function CoreEntryCard({
  icon,
  title,
  description,
  primaryLabel,
  onPrimary,
  secondary,
}: {
  icon: ReactNode
  title: string
  description: string
  primaryLabel: string
  onPrimary: () => void
  secondary?: { label: string; onClick: () => void }
}) {
  return (
    <Card className="flex h-full flex-col p-5">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground">{icon}</span>
        <h2 className="text-section-title">{title}</h2>
      </div>
      <p className="mt-2 max-w-md text-caption">{description}</p>
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-6">
        <Button size="sm" onClick={onPrimary}>
          {primaryLabel}
          <ArrowRight className="h-3.5 w-3.5" />
        </Button>
        {secondary ? (
          <Button size="sm" variant="ghost" onClick={secondary.onClick}>
            {secondary.label}
          </Button>
        ) : null}
      </div>
    </Card>
  )
}

export function TeacherWorkspace() {
  const [data, setData] = useState<TeacherWorkspaceData | null>(null)
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)

  const loadWorkspace = async () => {
    try {
      const workspace = await api.teacherWorkspace()
      setData(workspace)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '首页加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadWorkspace()
    api
      .listConversations({ mine: true })
      .then((list) => setConversations(list))
      .catch(() => setConversations([]))
  }, [])

  const courses = data?.courses ?? []
  const recentSession = data?.recent_sessions.find((session) => session.status === 'active') ?? null
  const recentConversation = conversations[0] ?? null
  const visibleCourses = courses.slice(0, COURSE_PREVIEW_LIMIT)

  return (
    <WorkspaceShell
      title="首页"
      description="选择课堂教学或自由讨论，开启多智能体协作。"
      action={
        <Button variant="outline" onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" />
          新建课程
        </Button>
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      {loading ? (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-2">
            {[0, 1].map((index) => (
              <Skeleton key={index} className="h-[168px] rounded-lg border border-border" />
            ))}
          </div>
          <Skeleton className="h-[220px] rounded-lg border border-border" />
        </div>
      ) : (
        <div className="space-y-8">
          <section aria-label="核心功能" className="grid gap-4 md:grid-cols-2">
            <CoreEntryCard
              icon={<Video className="h-4 w-4" />}
              title="智播课堂"
              description="组织多智能体协同课堂，结合课件与课程内容开展教学。"
              primaryLabel="创建智播课堂"
              onPrimary={() => navigate('/classroom?create=1')}
              secondary={
                recentSession
                  ? {
                      label: '进入最近课堂',
                      onClick: () =>
                        navigate(
                          `/courses/${recentSession.course_id}/sessions/${recentSession.id}`,
                        ),
                    }
                  : undefined
              }
            />
            <CoreEntryCard
              icon={<MessagesSquare className="h-4 w-4" />}
              title="自由讨论"
              description="自主组合 Agent，围绕学情、课程知识与专业问题展开讨论。"
              primaryLabel="发起自由讨论"
              onPrimary={() => navigate('/discussions?new=1')}
              secondary={
                recentConversation
                  ? {
                      label: '继续最近讨论',
                      onClick: () =>
                        navigate(`/discussions?conversation=${recentConversation.id}`),
                    }
                  : undefined
              }
            />
          </section>

          <section aria-label="我的课程">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-block-title">我的课程</h2>
              {courses.length > COURSE_PREVIEW_LIMIT ? (
                <Button size="sm" variant="ghost" onClick={() => navigate('/courses')}>
                  查看全部课程
                </Button>
              ) : null}
            </div>

            {courses.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border bg-card/60">
                <EmptyState
                  icon={<BookOpen className="h-4 w-4" />}
                  title="还没有课程"
                  description="从培养方案中选择一门课程，创建本学期教学班。"
                  action={
                    <Button size="sm" onClick={() => setCreateOpen(true)}>
                      创建第一门课程
                    </Button>
                  }
                />
              </div>
            ) : (
              <div className="divide-y divide-border rounded-lg border border-border bg-card">
                {visibleCourses.map((course) => (
                  <div
                    key={course.id}
                    className="flex cursor-pointer items-center gap-4 px-4 py-3.5 transition-colors hover:bg-muted/40"
                    onClick={() => navigate(`/courses/${course.id}`)}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-sm font-medium text-foreground">{course.name}</h3>
                        <Badge variant={course.status === 'active' ? 'success' : 'neutral'}>
                          {COURSE_STATUS_LABELS[course.status] ?? '未知状态'}
                        </Badge>
                      </div>
                      <p className="mt-1 truncate text-meta">
                        {course.class_name ?? '未设置班级'} · {course.term}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      className="shrink-0"
                      onClick={(event) => {
                        event.stopPropagation()
                        navigate(`/courses/${course.id}`)
                      }}
                    >
                      进入课程
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      <CreateCourseDialog open={createOpen} onOpenChange={setCreateOpen} onCreated={loadWorkspace} />
    </WorkspaceShell>
  )
}
