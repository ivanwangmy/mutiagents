import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {
  BarChart3,
  BookOpen,
  Copy,
  LayoutGrid,
  MessagesSquare,
  MonitorPlay,
  Presentation,
  Radio,
  Sparkles,
  Ticket,
  UserMinus,
  Users,
} from 'lucide-react'
import { CourseKnowledgePanel } from '../components/knowledge/CourseKnowledgePanel'
import { LearningInsightsPanel } from '../components/learning/LearningInsightsPanel'
import { CoursePresentationsPanel } from '../components/presentations/CoursePresentationsPanel'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Field, Input } from '../components/ui/input'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/states'
import { Tabs, type TabItem } from '../components/ui/tabs'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { ClassroomSessionOut } from '../types/classroom'
import type { CourseInvitation, CourseMember, CourseSummary } from '../types/user'

type CourseTab = 'overview' | 'presentations' | 'knowledge' | 'insights' | 'members'

const STATUS_LABEL: Record<string, string> = {
  active: '有效',
  revoked: '已撤销',
  expired: '已过期',
  used_up: '已用尽',
}

function MetaRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-6 border-b border-border/60 py-2.5 last:border-0">
      <span className="shrink-0 text-xs text-muted-foreground">{label}</span>
      <span className="min-w-0 text-right text-xs font-medium text-foreground/90">{children}</span>
    </div>
  )
}

export function CourseDetailPage({ courseId }: { courseId: string }) {
  const user = useAuth((state) => state.user)
  const [course, setCourse] = useState<CourseSummary | null>(null)
  const [members, setMembers] = useState<CourseMember[]>([])
  const [invitations, setInvitations] = useState<CourseInvitation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<CourseInvitation | null>(null)
  const [copied, setCopied] = useState(false)
  const [invForm, setInvForm] = useState({ days: '7', uses: '100' })
  const [busy, setBusy] = useState(false)
  const [joinCode, setJoinCode] = useState('')
  const [joining, setJoining] = useState(false)
  const [tab, setTab] = useState<CourseTab>('overview')
  const [sessions, setSessions] = useState<ClassroomSessionOut[]>([])
  const [enteringId, setEnteringId] = useState<string | null>(null)

  const isOwner = !!course && !!user && course.teacher_id === user.id

  const load = async () => {
    try {
      const detail = await api.getCourse(courseId)
      const memberList = await api.listMembers(courseId)
      setCourse(detail)
      setMembers(memberList)
      if (user && detail.teacher_id === user.id) {
        setInvitations(await api.listInvitations(courseId))
        setSessions([])
      } else {
        setSessions(await api.listSessions(courseId).catch(() => []))
      }
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '课程加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseId])

  const createInvitation = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    try {
      const invitation = await api.createInvitation(courseId, {
        valid_days: Number(invForm.days),
        max_uses: Number(invForm.uses),
      })
      setCreated(invitation)
      setCopied(false)
      setInvitations(await api.listInvitations(courseId))
    } catch (err) {
      setError(err instanceof Error ? err.message : '邀请码创建失败')
    } finally {
      setBusy(false)
    }
  }

  const revoke = async (invitationId: string) => {
    try {
      await api.revokeInvitation(courseId, invitationId)
      setInvitations(await api.listInvitations(courseId))
    } catch (err) {
      setError(err instanceof Error ? err.message : '撤销失败')
    }
  }

  const removeMember = async (member: CourseMember) => {
    if (!window.confirm(`确定将 ${member.name} 移出课程？`)) return
    try {
      await api.removeMember(courseId, member.user_id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : '移除失败')
    }
  }

  const leave = async () => {
    if (!window.confirm('确定退出该课程？')) return
    try {
      await api.leaveCourse(courseId)
      navigate('/')
    } catch (err) {
      setError(err instanceof Error ? err.message : '退出失败')
    }
  }

  const joinSession = async () => {
    const code = joinCode.trim().toUpperCase()
    if (!code) return
    setJoining(true)
    setError(null)
    try {
      const session = await api.joinSession({ invite_code: code })
      navigate(`/courses/${courseId}/sessions/${session.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : '加入课堂失败')
    } finally {
      setJoining(false)
    }
  }

  const enterSession = async (session: ClassroomSessionOut) => {
    if (enteringId) return
    setEnteringId(session.id)
    setError(null)
    try {
      const joined = await api.joinSession({ session_id: session.id })
      navigate(`/courses/${courseId}/sessions/${joined.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : '进入课堂失败')
    } finally {
      setEnteringId(null)
    }
  }

  const copyCode = async (code: string) => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  const tabs: TabItem<CourseTab>[] = [
    { value: 'overview', label: '概览', icon: <LayoutGrid className="h-3.5 w-3.5" /> },
    { value: 'presentations', label: '课件', icon: <Presentation className="h-3.5 w-3.5" /> },
    { value: 'knowledge', label: '知识', icon: <BookOpen className="h-3.5 w-3.5" /> },
    { value: 'insights', label: '学情', icon: <BarChart3 className="h-3.5 w-3.5" /> },
    { value: 'members', label: '成员', icon: <Users className="h-3.5 w-3.5" />, count: members.length },
  ]

  return (
    <WorkspaceShell
      title={course?.name ?? '课程空间'}
      description={
        course
          ? `${course.teacher_name ?? '教师'} · ${course.class_name ?? '未设置班级'} · ${course.term} · ${course.member_count} 名学生`
          : '正在读取课程信息'
      }
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => navigate(`/discussions?course=${courseId}`)}>
            <MessagesSquare className="h-4 w-4" />
            课程讨论
          </Button>
          {isOwner ? (
            <Button variant="outline" onClick={() => navigate(`/courses/${courseId}/design`)}>
              <Sparkles className="h-4 w-4" />
              课程设计讨论
            </Button>
          ) : null}
        </div>
      }
    >
      {loading ? (
        <Card>
          <LoadingState label="课程加载中…" />
        </Card>
      ) : error && !course ? (
        <Card>
          <ErrorState message={error} className="m-5" />
        </Card>
      ) : course ? (
        <div className="space-y-5">
          <Tabs items={tabs} value={tab} onChange={setTab} />

          {tab === 'overview' ? (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle>课程信息</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="flex flex-col">
                    <MetaRow label="课程状态">
                      <Badge variant={course.status === 'active' ? 'success' : 'neutral'}>
                        {course.status === 'active' ? '进行中' : '已归档'}
                      </Badge>
                    </MetaRow>
                    <MetaRow label="授课教师">{course.teacher_name ?? '—'}</MetaRow>
                    <MetaRow label="学期">{course.term}</MetaRow>
                    <MetaRow label="班级">{course.class_name ?? '未设置'}</MetaRow>
                    <MetaRow label="学生人数">{course.member_count} 人</MetaRow>
                  </div>
                  <p className="mt-4 rounded-lg bg-muted/50 px-3.5 py-3 text-xs leading-6 text-foreground/75">
                    {course.description?.trim() || '本课程尚未填写课程简介。'}
                  </p>
                  {!isOwner && user?.role === 'student' ? (
                    <div className="mt-4 flex justify-end border-t border-border/60 pt-3">
                      <Button variant="danger-ghost" size="sm" onClick={leave}>
                        退出课程
                      </Button>
                    </div>
                  ) : null}
                </CardContent>
              </Card>

              <div className="space-y-4">
                {!isOwner && sessions.length > 0 ? (
                  <Card>
                    <CardHeader className="pb-3">
                      <CardTitle className="flex items-center gap-2">
                        <Radio className="h-3.5 w-3.5 text-success" />
                        进行中的课堂
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2">
                      {sessions.map((session) => (
                        <div
                          key={session.id}
                          className="flex items-center justify-between gap-2 rounded-lg border border-border px-2.5 py-2"
                        >
                          <div className="min-w-0">
                            <p className="truncate text-xs font-medium">{session.title}</p>
                            <p className="mt-0.5 text-[10px] text-muted-foreground">
                              第 {session.current_slide_index}/{session.slide_count} 页 ·{' '}
                              {session.participants.length} 人在线
                            </p>
                          </div>
                          <Button
                            size="sm"
                            disabled={enteringId === session.id}
                            onClick={() => void enterSession(session)}
                          >
                            {enteringId === session.id ? '进入中…' : '进入'}
                          </Button>
                        </div>
                      ))}
                    </CardContent>
                  </Card>
                ) : null}

                {!isOwner ? (
                  <Card>
                    <CardHeader className="pb-3">
                      <CardTitle className="flex items-center gap-2">
                        <MonitorPlay className="h-3.5 w-3.5 text-primary" />
                        加入实时课堂
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3">
                      <p className="text-xs leading-5 text-muted-foreground">
                        课堂开始后，输入教师提供的课堂邀请码即可进入。
                      </p>
                      <div className="flex items-end gap-2">
                        <Field label="课堂邀请码">
                          <Input
                            placeholder="输入邀请码"
                            value={joinCode}
                            onChange={(event) => setJoinCode(event.target.value.toUpperCase())}
                            className="w-full font-mono tracking-[0.2em]"
                          />
                        </Field>
                        <Button type="button" disabled={joining || !joinCode.trim()} onClick={() => void joinSession()}>
                          {joining ? '加入中…' : '加入'}
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                ) : null}

                {isOwner ? (
                  <Card>
                    <CardHeader className="pb-3">
                      <CardTitle className="flex items-center gap-2">
                        <Ticket className="h-3.5 w-3.5 text-primary" />
                        邀请码管理
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3">
                      <form className="flex flex-wrap items-end gap-2" onSubmit={createInvitation}>
                        <Field label="有效期（天）">
                          <Input
                            type="number"
                            min={1}
                            max={30}
                            className="w-[92px]"
                            value={invForm.days}
                            onChange={(event) => setInvForm((prev) => ({ ...prev, days: event.target.value }))}
                          />
                        </Field>
                        <Field label="使用次数">
                          <Input
                            type="number"
                            min={1}
                            max={500}
                            className="w-[96px]"
                            value={invForm.uses}
                            onChange={(event) => setInvForm((prev) => ({ ...prev, uses: event.target.value }))}
                          />
                        </Field>
                        <Button type="submit" variant="outline" disabled={busy}>
                          {busy ? '生成中…' : '生成邀请码'}
                        </Button>
                      </form>

                      {created?.code ? (
                        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-primary/20 bg-primary-soft/70 px-3 py-2.5">
                          <span className="text-[11px] text-muted-foreground">仅显示一次</span>
                          <code className="font-mono text-sm font-semibold tracking-[0.2em] text-primary">
                            {created.code}
                          </code>
                          <Button
                            variant="ghost"
                            size="xs"
                            className="ml-auto"
                            onClick={() => created.code && copyCode(created.code)}
                          >
                            <Copy className="h-3 w-3" />
                            {copied ? '已复制' : '复制'}
                          </Button>
                        </div>
                      ) : null}

                      {invitations.length === 0 ? (
                        <p className="py-2 text-center text-[11px] text-muted-foreground">
                          还没有生成邀请码
                        </p>
                      ) : (
                        <div className="max-h-[220px] divide-y divide-border/70 overflow-y-auto scrollbar-thin">
                          {invitations.map((invitation) => (
                            <div
                              key={invitation.id}
                              className="flex items-center justify-between gap-2 py-2 text-[11px]"
                            >
                              <div className="flex min-w-0 items-center gap-1.5">
                                <code className="font-mono text-foreground/80">
                                  {invitation.code_prefix}••••
                                </code>
                                <Badge
                                  variant={
                                    invitation.status === 'active'
                                      ? 'success'
                                      : invitation.status === 'revoked'
                                        ? 'danger'
                                        : 'outline'
                                  }
                                >
                                  {STATUS_LABEL[invitation.status] ?? invitation.status}
                                </Badge>
                              </div>
                              <div className="flex shrink-0 items-center gap-2 text-muted-foreground">
                                <span className="tabular-nums">
                                  {invitation.used_count}/{invitation.max_uses}
                                </span>
                                {invitation.status === 'active' ? (
                                  <Button variant="ghost" size="xs" onClick={() => void revoke(invitation.id)}>
                                    撤销
                                  </Button>
                                ) : null}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ) : null}

                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2">
                      <Users className="h-3.5 w-3.5 text-primary" />
                      课程成员
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    {members.length === 0 ? (
                      <p className="py-4 text-center text-xs text-muted-foreground">还没有学生加入</p>
                    ) : (
                      <div className="space-y-2.5">
                        {members.slice(0, 4).map((member) => (
                          <div key={member.user_id} className="flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <p className="truncate text-xs font-medium">{member.name}</p>
                              <p className="truncate text-[11px] text-muted-foreground">
                                {isOwner && member.student_no ? `学号 ${member.student_no}` : '学生'}
                              </p>
                            </div>
                            <span className="shrink-0 text-[11px] text-muted-foreground">
                              {new Date(member.joined_at).toLocaleDateString('zh-CN')}
                            </span>
                          </div>
                        ))}
                        <Button
                          variant="ghost"
                          size="sm"
                          className="w-full justify-between text-muted-foreground"
                          onClick={() => setTab('members')}
                        >
                          查看全部 {members.length} 位成员
                          <Users className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          ) : null}

          {tab === 'presentations' ? (
            <CoursePresentationsPanel key={course.id} courseId={course.id} isOwner={isOwner} />
          ) : null}

          {tab === 'knowledge' ? <CourseKnowledgePanel courseId={course.id} canUpload={isOwner} /> : null}

          {tab === 'insights' ? (
            <LearningInsightsPanel course={course} members={members} isOwner={isOwner} />
          ) : null}

          {tab === 'members' ? (
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <CardTitle>课程成员</CardTitle>
                <span className="text-[11px] text-muted-foreground">共 {members.length} 人</span>
              </CardHeader>
              <CardContent className="p-0">
                {members.length === 0 ? (
                  <EmptyState title="还没有学生加入" description="生成邀请码并分享给学生，即可开始组建班级。" />
                ) : (
                  <div className="divide-y divide-border/70 border-t border-border/70">
                    {members.map((member) => (
                      <div
                        key={member.user_id}
                        className="flex flex-wrap items-center justify-between gap-2 px-5 py-2.5"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-[13px] font-medium">{member.name}</p>
                          <p className="truncate text-[11px] text-muted-foreground">
                            {isOwner && member.student_no ? `学号 ${member.student_no} · ` : ''}
                            加入于 {new Date(member.joined_at).toLocaleString('zh-CN')}
                          </p>
                        </div>
                        {isOwner ? (
                          <Button
                            variant="danger-ghost"
                            size="xs"
                            onClick={() => void removeMember(member)}
                          >
                            <UserMinus className="h-3 w-3" />
                            移出
                          </Button>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}

          {error && course ? <ErrorState message={error} /> : null}
        </div>
      ) : null}
    </WorkspaceShell>
  )
}
