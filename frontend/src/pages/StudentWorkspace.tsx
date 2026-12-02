import { useEffect, useState, type ReactNode } from 'react'
import { ArrowRight, BookOpen, MessagesSquare, Video } from 'lucide-react'
import { JoinCourseBar } from '../components/course/JoinCourseBar'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import type { ConversationSummary } from '../types/classroom'
import type { CourseSummary } from '../types/user'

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

export function StudentWorkspace() {
  const [courses, setCourses] = useState<CourseSummary[]>([])
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [activeClassrooms, setActiveClassrooms] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = async () => {
    try {
      const list = await api.listCourses()
      setCourses(list)
      setError(null)
      const [sessionGroups, talks] = await Promise.all([
        Promise.all(list.map((course) => api.listSessions(course.id).catch(() => []))),
        api.listConversations({ mine: true }).catch(() => []),
      ])
      setActiveClassrooms(sessionGroups.flat().length)
      setConversations(talks)
    } catch (err) {
      setError(err instanceof Error ? err.message : '首页加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const recentConversation = conversations[0] ?? null
  const visibleCourses = courses.slice(0, COURSE_PREVIEW_LIMIT)

  return (
    <WorkspaceShell
      title="首页"
      description="进入课堂学习，或自主发起多智能体讨论。"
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
              description={
                activeClassrooms > 0
                  ? '有课堂正在进行，进入后可跟随教师课件学习并参与讨论。'
                  : '教师开课后可进入课堂，跟随课件与多智能体讨论学习。'
              }
              primaryLabel={activeClassrooms > 0 ? '进入课堂' : '查看课堂'}
              onPrimary={() => navigate('/classroom')}
            />
            <CoreEntryCard
              icon={<MessagesSquare className="h-4 w-4" />}
              title="自由讨论"
              description="自主选择 Agent，就课程知识、学习方法与专业问题展开讨论。"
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

          <JoinCourseBar onJoined={load} />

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
                  title="还没有加入课程"
                  description="向任课教师索取邀请码，在上方输入后即可加入课程并查看课件。"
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
                        {course.teacher_name ?? '教师'} · {course.class_name ?? '未设置班级'} ·{' '}
                        {course.term}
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
    </WorkspaceShell>
  )
}
