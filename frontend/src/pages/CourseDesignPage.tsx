import { useEffect, useState } from 'react'
import { Plus, Sparkles, Trash2 } from 'lucide-react'
import { DiscussionPanel } from '../components/classroom/DiscussionPanel'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import { Dialog, DialogContent, DialogTitle } from '../components/ui/dialog'
import { Field, Input } from '../components/ui/input'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import { useClassroomStore } from '../store/classroom'
import type { DesignDiscussion } from '../types/teacher'
import type { CourseSummary } from '../types/user'

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function CourseDesignPage({ courseId }: { courseId: string }) {
  const user = useAuth((state) => state.user)
  const agents = useClassroomStore((state) => state.agents)
  const loadAgents = useClassroomStore((state) => state.loadAgents)
  const openConversation = useClassroomStore((state) => state.openConversation)
  const closeConversation = useClassroomStore((state) => state.closeConversation)

  const [course, setCourse] = useState<CourseSummary | null>(null)
  const [discussions, setDiscussions] = useState<DesignDiscussion[]>([])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [selectedAgents, setSelectedAgents] = useState<string[]>(['mia'])
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void loadAgents()
  }, [loadAgents])

  useEffect(() => {
    let cancelled = false
    Promise.all([api.getCourse(courseId), api.teacherDesignDiscussions(courseId)])
      .then(([detail, list]) => {
        if (cancelled) return
        setCourse(detail)
        setDiscussions(list.discussions)
        setError(null)
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '课程设计空间加载失败')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [courseId])

  useEffect(() => {
    return () => closeConversation()
  }, [closeConversation])

  const isOwner = !!course && !!user && course.teacher_id === user.id
  const active = discussions.find((item) => item.id === activeId) ?? null

  const openDialog = () => {
    setOpen(true)
    setFormError(null)
    setTitle(course ? `${course.name} · 课程设计讨论` : '')
    setSelectedAgents(['mia'])
  }

  const toggleAgent = (agentId: string) => {
    setSelectedAgents((current) => {
      if (current.includes(agentId)) {
        return current.length === 1 ? current : current.filter((item) => item !== agentId)
      }
      if (current.length >= 3) return current
      return [...current, agentId]
    })
  }

  const createDiscussion = async () => {
    if (!course) return
    setSubmitting(true)
    setFormError(null)
    try {
      const created = await api.createTeacherDesignDiscussion({
        course_id: course.id,
        title: title.trim() || undefined,
        agent_ids: selectedAgents,
      })
      setDiscussions((current) => [created, ...current])
      setOpen(false)
      setActiveId(created.id)
      await openConversation(created.id)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '创建失败')
    } finally {
      setSubmitting(false)
    }
  }

  const selectDiscussion = async (discussion: DesignDiscussion) => {
    setActiveId(discussion.id)
    await openConversation(discussion.id)
  }

  const removeDiscussion = async (discussion: DesignDiscussion) => {
    if (!window.confirm(`删除「${discussion.title}」？讨论记录将一并删除。`)) return
    setBusy(true)
    try {
      await api.deleteTeacherDesignDiscussion(discussion.id)
      setDiscussions((current) => current.filter((item) => item.id !== discussion.id))
      if (activeId === discussion.id) {
        setActiveId(null)
        closeConversation()
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <WorkspaceShell
      title={course ? `课程设计 · ${course.name}` : '课程设计讨论'}
      description="与 1–3 个 Agent 讨论课程目标、难点与课堂活动；Mia 会以教师模式参与并引用真实课程资料"
      action={
        <Button onClick={openDialog} disabled={!isOwner}>
          <Plus className="h-4 w-4" />
          新建设计讨论
        </Button>
      }
    >
      {error ? (
        <div className="mb-4 rounded-lg border border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">
          {error}
        </div>
      ) : null}

      {loading ? (
        <p className="text-sm text-muted-foreground">加载中…</p>
      ) : course && !isOwner ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            课程设计空间仅课程负责人可用。
          </CardContent>
        </Card>
      ) : course ? (
        <div className="grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
          <div className="flex flex-col rounded-xl border border-border bg-card shadow-card">
            <div className="flex items-center justify-between border-b border-border/70 px-4 py-3">
              <h2 className="text-xs font-semibold text-foreground/80">设计讨论</h2>
              <span className="text-[10px] tabular-nums text-muted-foreground">
                {discussions.length}
              </span>
            </div>
            <div className="max-h-[calc(100dvh-260px)] space-y-1 overflow-y-auto p-2 scrollbar-thin">
              {discussions.map((discussion) => (
                <button
                  key={discussion.id}
                  type="button"
                  onClick={() => void selectDiscussion(discussion)}
                  className={`w-full rounded-lg border px-3 py-2.5 text-left transition-colors ${
                    activeId === discussion.id
                      ? 'border-primary/25 bg-primary-soft/70'
                      : 'border-transparent hover:border-border hover:bg-muted/50'
                  }`}
                >
                  <p className="truncate text-xs font-medium">{discussion.title}</p>
                  <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                    {discussion.last_message || '还没有发言'}
                  </p>
                  <p className="mt-1 text-[10px] text-muted-foreground/80">
                    {formatTime(discussion.updated_at)} · {discussion.agents.length} 位 Agent
                  </p>
                </button>
              ))}
              {discussions.length === 0 ? (
                <div className="px-3 py-8 text-center">
                  <Sparkles className="mx-auto h-5 w-5 text-muted-foreground/50" />
                  <p className="mt-2 text-[11px] leading-5 text-muted-foreground">
                    还没有设计讨论
                  </p>
                  <Button className="mt-3" size="xs" variant="outline" onClick={openDialog}>
                    新建讨论
                  </Button>
                </div>
              ) : null}
            </div>
          </div>

          <Card className="flex h-[calc(100dvh-220px)] min-h-[420px] flex-col overflow-hidden">
            {active ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2.5">
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <span className="truncate text-xs font-semibold">{active.title}</span>
                    {active.agents.map((agent) => (
                      <Badge key={agent.id} variant="outline" className="text-[10px]">
                        {agent.name}
                        {agent.role_label ? ` · ${agent.role_label}` : ''}
                      </Badge>
                    ))}
                    {active.selected_agent_ids.includes('mia') ? (
                      <Badge variant="success" className="text-[10px]">
                        Mia 教师模式
                      </Badge>
                    ) : null}
                  </div>
                  <Button
                    variant="danger-ghost"
                    size="xs"
                    disabled={busy}
                    onClick={() => void removeDiscussion(active)}
                  >
                    <Trash2 className="h-3 w-3" />
                    删除
                  </Button>
                </div>
                <DiscussionPanel
                  heading="课程设计讨论"
                  emptyHint="参与者已就绪。先说明本课目标或学生卡点，再让 Agent 给出可核对的设计建议。"
                  onNewConversation={openDialog}
                />
              </>
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6 text-center">
                <Sparkles className="h-8 w-8 text-muted-foreground/60" />
                <p className="text-sm font-medium">开始一次课程设计讨论</p>
                <p className="max-w-md text-xs leading-relaxed text-muted-foreground">
                  选择 1–3 位 Agent，围绕课时安排、学生难点或课堂活动展开。
                  服务端会注入课程、课件、测评与学情摘要，Mia 以教师模式回应并标注依据。
                </p>
                <Button className="mt-2" size="sm" onClick={openDialog}>
                  <Plus className="h-4 w-4" />
                  新建设计讨论
                </Button>
              </div>
            )}
          </Card>
        </div>
      ) : null}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="left-1/2 top-1/2 w-[460px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-xl p-6">
          <DialogTitle>新建课程设计讨论</DialogTitle>
          <div className="mt-4 space-y-3">
            <Field label="讨论主题">
              <Input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="例如：第三周难点拆解与课堂活动设计"
              />
            </Field>
            <div>
              <p className="mb-1.5 text-xs font-medium">参与者（1–3 位）</p>
              <div className="space-y-1.5">
                {agents.map((agent) => {
                  const checked = selectedAgents.includes(agent.id)
                  return (
                    <button
                      key={agent.id}
                      type="button"
                      onClick={() => toggleAgent(agent.id)}
                      className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-xs ${
                        checked
                          ? 'border-primary/50 bg-primary-soft'
                          : 'border-border hover:border-primary/30'
                      }`}
                    >
                      <span>
                        <span className="font-medium">{agent.name}</span>
                        <span className="ml-1.5 text-muted-foreground">
                          {agent.role_label}
                        </span>
                      </span>
                      {checked ? <Badge variant="success">已选择</Badge> : null}
                    </button>
                  )
                })}
              </div>
              <p className="mt-1.5 text-[11px] text-muted-foreground">
                选择 Mia 时自动进入教师模式；最多选择 3 位。
              </p>
            </div>
            {formError ? <p className="text-xs text-danger">{formError}</p> : null}
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setOpen(false)}>
                取消
              </Button>
              <Button type="button" onClick={() => void createDiscussion()} disabled={submitting}>
                {submitting ? '创建中…' : '创建讨论'}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </WorkspaceShell>
  )
}
