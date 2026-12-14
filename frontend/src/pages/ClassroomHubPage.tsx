import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  BookOpen,
  CalendarClock,
  CircleAlert,
  History,
  Plus,
  Radio,
  Ticket,
  Users,
} from 'lucide-react'
import { CreateClassroomDialog } from '../components/classroom/CreateClassroomDialog'
import { AgentAvatar } from '../components/classroom/AgentAvatar'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { Tabs } from '../components/ui/tabs'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { AgentSummary, ClassroomSessionOut } from '../types/classroom'
import type { CourseSummary } from '../types/user'

type ClassroomTab = 'active' | 'history'

function formatTime(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatRange(start: string | null, end: string | null): string {
  if (!start) return '—'
  const from = new Date(start)
  if (!end) return `${formatTime(start)} 开始`
  const minutes = Math.max(0, Math.round((new Date(end).getTime() - from.getTime()) / 60000))
  return `${formatTime(start)} · ${minutes} 分钟`
}

/**
 * 智播课堂列表：教师创建与管理课堂，学生加入与回看。
 * 只展示当前用户有权访问的课程课堂。
 */
export function ClassroomHubPage() {
  const user = useAuth((state) => state.user)
  const isTeacher = user?.role === 'teacher'
  const [courses, setCourses] = useState<CourseSummary[]>([])
  const [sessions, setSessions] = useState<ClassroomSessionOut[]>([])
  const [agents, setAgents] = useState<AgentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<ClassroomTab>('active')
  const [createOpen, setCreateOpen] = useState(false)
  const [inviteCode, setInviteCode] = useState('')
  const [joining, setJoining] = useState(false)
  const [enteringId, setEnteringId] = useState<string | null>(null)
  const [joinError, setJoinError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  const load = async () => {
    try {
      const list = await api.listCourses()
      const [agentList, groups] = await Promise.all([
        api.listAgents().catch(() => [] as AgentSummary[]),
        Promise.all(list.map((course) => api.listSessions(course.id, true, true).catch(() => []))),
      ])
      setCourses(list)
      setAgents(agentList)
      setSessions(groups.flat())
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '课堂信息加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  // 支持从首页直接打开创建课堂向导。
  useEffect(() => {
    if (!isTeacher || loading || courses.length === 0) return
    if (new URLSearchParams(window.location.search).get('create') !== '1') return
    setCreateOpen(true)
    window.history.replaceState({}, '', '/classroom')
  }, [isTeacher, loading, courses.length])

  const courseNames = useMemo(() => {
    const map = new Map<string, string>()
    courses.forEach((course) => map.set(course.id, course.name))
    return map
  }, [courses])

  const agentMap = useMemo(() => {
    const map = new Map<string, AgentSummary>()
    agents.forEach((agent) => map.set(agent.id, agent))
    return map
  }, [agents])

  const activeSessions = useMemo(
    () =>
      sessions
        .filter((session) => session.status === 'active')
        .sort((a, b) => (b.started_at ?? '').localeCompare(a.started_at ?? '')),
    [sessions],
  )
  const historySessions = useMemo(
    () =>
      sessions
        .filter((session) => session.status !== 'active')
        .sort((a, b) => (b.started_at ?? '').localeCompare(a.started_at ?? '')),
    [sessions],
  )
  const visibleSessions = useMemo(() => {
    const base = tab === 'active' ? activeSessions : historySessions
    const keyword = search.trim().toLowerCase()
    if (!keyword) return base
    return base.filter((session) => {
      const course = courseNames.get(session.course_id) ?? ''
      return (
        session.title.toLowerCase().includes(keyword) ||
        course.toLowerCase().includes(keyword)
      )
    })
  }, [tab, activeSessions, historySessions, search, courseNames])

  const joinClassroom = async (event: FormEvent) => {
    event.preventDefault()
    if (!inviteCode.trim()) return
    setJoining(true)
    setJoinError(null)
    try {
      const session = await api.joinSession({ invite_code: inviteCode.trim().toUpperCase() })
      navigate(`/courses/${session.course_id}/sessions/${session.id}`)
    } catch (err) {
      setJoinError(err instanceof Error ? err.message : '加入课堂失败')
    } finally {
      setJoining(false)
    }
  }

  // 学生进入课程内的进行中课堂时需先加入课堂会话，教师本人已是课堂参与者。
  const enterSession = async (session: ClassroomSessionOut) => {
    if (isTeacher || session.status !== 'active') {
      navigate(`/courses/${session.course_id}/sessions/${session.id}`)
      return
    }
    if (enteringId) return
    setEnteringId(session.id)
    setJoinError(null)
    try {
      const joined = await api.joinSession({ session_id: session.id })
      navigate(`/courses/${joined.course_id}/sessions/${joined.id}`)
    } catch (err) {
      setJoinError(err instanceof Error ? err.message : '加入课堂失败')
    } finally {
      setEnteringId(null)
    }
  }

  const renderAgents = (session: ClassroomSessionOut) => {
    const list = session.agent_ids
      .map((agentId) => agentMap.get(agentId))
      .filter((agent): agent is AgentSummary => !!agent)
    if (list.length === 0) {
      return <span className="text-[11px] text-muted-foreground">Agent 组合待课堂创建后确定</span>
    }
    return (
      <span className="inline-flex items-center gap-1.5">
        <span className="flex -space-x-1.5">
          {list.map((agent) => (
            <AgentAvatar key={agent.id} agent={agent} size="xs" />
          ))}
        </span>
        <span className="truncate text-[11px] text-muted-foreground">
          {list.map((agent) => agent.name).join(' · ')}
        </span>
      </span>
    )
  }

  return (
    <WorkspaceShell
      title="智播课堂"
      description={
        isTeacher
          ? '为课堂设计 Agent 组合，围绕课件组织多智能体协同教学，学生跟随课件参与讨论'
          : '进入正在进行的课堂，跟随教师课件与多智能体讨论学习，也可回看课程历史课堂'
      }
      action={
        isTeacher ? (
          <Button
            onClick={() => {
              setCreateOpen(true)
            }}
            disabled={courses.length === 0}
            title={courses.length === 0 ? '请先在课程空间创建课程' : '创建智播课堂'}
          >
            <Plus className="h-4 w-4" />
            创建课堂
          </Button>
        ) : null
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      {!isTeacher ? (
        <section className="mb-5 rounded-xl border border-border bg-card p-5 shadow-card">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-md bg-primary-soft text-primary">
              <Ticket className="h-4 w-4" />
            </span>
            <div>
              <p className="text-block-title">加入课堂</p>
              <p className="text-meta">输入教师提供的课堂邀请码，直接进入实时课堂</p>
            </div>
          </div>
          <form className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center" onSubmit={joinClassroom}>
            <Input
              value={inviteCode}
              onChange={(event) => setInviteCode(event.target.value.toUpperCase())}
              placeholder="课堂邀请码"
              aria-label="课堂邀请码"
              className="font-mono tracking-[0.18em] sm:max-w-[280px]"
              maxLength={32}
            />
            <Button type="submit" disabled={joining || !inviteCode.trim()}>
              {joining ? '加入中…' : '进入课堂'}
            </Button>
            {joinError ? (
              <p className="flex items-center gap-1.5 text-[11px] text-danger">
                <CircleAlert className="h-3.5 w-3.5" />
                {joinError}
              </p>
            ) : null}
          </form>
        </section>
      ) : null}

      <section>
        <Tabs<ClassroomTab>
          items={[
            {
              value: 'active',
              label: '进行中',
              icon: <Radio className="h-3.5 w-3.5" />,
              count: activeSessions.length,
            },
            {
              value: 'history',
              label: '历史课堂',
              icon: <History className="h-3.5 w-3.5" />,
              count: historySessions.length,
            },
          ]}
          value={tab}
          onChange={setTab}
        />
        {sessions.length > 0 ? (
          <div className="mt-3">
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="搜索课堂名称或课程"
              aria-label="搜索课堂"
            />
          </div>
        ) : null}

        <div className="mt-4">
          {loading ? (
            <div className="space-y-2">
              {[0, 1, 2].map((index) => (
                <Skeleton key={index} className="h-[74px] rounded-xl border border-border" />
              ))}
            </div>
          ) : visibleSessions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border bg-card/60">
              {tab === 'active' ? (
                <EmptyState
                  icon={<Radio className="h-4 w-4" />}
                  title="当前没有进行中的课堂"
                  description={
                    isTeacher
                      ? '创建课堂后，这里会显示正在进行的课堂，学生可凭邀请码加入。'
                      : '教师开课后，可在此直接进入，或使用课堂邀请码加入。'
                  }
                  action={
                    isTeacher ? (
                      <Button size="sm" onClick={() => setCreateOpen(true)} disabled={courses.length === 0}>
                        <Plus className="h-3.5 w-3.5" />
                        创建课堂
                      </Button>
                    ) : null
                  }
                />
              ) : (
                <EmptyState
                  icon={<History className="h-4 w-4" />}
                  title="还没有历史课堂"
                  description={
                    isTeacher
                      ? '课堂结束后会自动进入历史课堂，可随时回看课件与多智能体讨论记录。'
                      : '课程课堂结束后，会在这里保留可回看的记录。'
                  }
                />
              )}
            </div>
          ) : (
            <div className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card shadow-card">
              {visibleSessions.map((session) => {
                const active = session.status === 'active'
                const archived = session.status === 'archived'
                const statusLabel = active ? '进行中' : archived ? '已归档' : '已结束'
                return (
                  <div
                    key={session.id}
                    className="flex flex-col gap-2 px-4 py-3 transition-colors hover:bg-muted/30 sm:flex-row sm:items-center"
                  >
                    <span
                      className={
                        active
                          ? 'flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-success/10 text-success'
                          : 'flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground'
                      }
                    >
                      {active ? <Radio className="h-4 w-4" /> : <History className="h-4 w-4" />}
                    </span>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="truncate text-[13px] font-medium text-foreground">
                          {session.title}
                        </span>
                        <Badge variant={active ? 'success' : archived ? 'outline' : 'neutral'}>
                          {statusLabel}
                        </Badge>
                      </div>
                      <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-muted-foreground">
                        <span className="inline-flex items-center gap-1">
                          <BookOpen className="h-3 w-3" />
                          {courseNames.get(session.course_id) ?? '课程'}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <CalendarClock className="h-3 w-3" />
                          {active
                            ? formatTime(session.started_at)
                            : formatRange(session.started_at, session.ended_at)}
                        </span>
                        <span>
                          第 {session.current_slide_index}/{session.slide_count} 页
                        </span>
                        {active ? (
                          <span className="inline-flex items-center gap-1">
                            <Users className="h-3 w-3" />
                            {session.participants.length} 人在线
                          </span>
                        ) : null}
                      </p>
                      <div className="mt-1.5">{renderAgents(session)}</div>
                    </div>

                    <Button
                      variant={active ? 'default' : 'outline'}
                      size="sm"
                      className="shrink-0 self-start sm:self-center"
                      disabled={enteringId === session.id}
                      onClick={() => void enterSession(session)}
                    >
                      {active
                        ? enteringId === session.id
                          ? '进入中…'
                          : '进入课堂'
                        : '查看回放'}
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </section>

      <section className="mt-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-block-title">我的课程</h2>
          <button
            type="button"
            onClick={() => navigate('/courses')}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
          >
            全部课程
            <ArrowRight className="h-3 w-3" />
          </button>
        </div>
        {loading ? (
          <Skeleton className="h-[64px] rounded-xl border border-border" />
        ) : courses.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border bg-card/60 px-4 py-8 text-center text-xs text-muted-foreground">
            还没有课程。{isTeacher ? '先创建课程，再上传课件开课。' : '加入课程后即可参与课堂。'}
          </p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {courses.map((course) => (
              <button
                key={course.id}
                type="button"
                onClick={() => navigate(`/courses/${course.id}`)}
                className="group flex items-center gap-2.5 rounded-lg border border-border bg-card px-3.5 py-3 text-left shadow-card transition-colors hover:border-input"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium text-foreground">{course.name}</span>
                  <span className="mt-0.5 block truncate text-meta">
                    {course.class_name ?? '未设置班级'} · {course.term}
                  </span>
                </span>
                <Badge variant={course.status === 'active' ? 'success' : 'neutral'}>
                  {course.status === 'active' ? '进行中' : '已归档'}
                </Badge>
              </button>
            ))}
          </div>
        )}
      </section>

      {isTeacher ? (
        <CreateClassroomDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          courses={courses}
          onCreated={load}
        />
      ) : null}
    </WorkspaceShell>
  )
}
