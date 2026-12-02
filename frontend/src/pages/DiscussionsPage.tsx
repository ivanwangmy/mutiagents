import { useEffect, useMemo, useState } from 'react'
import {
  Bot,
  BookOpen,
  Clock3,
  History,
  MessageSquarePlus,
  Plus,
  Search,
  Trash2,
} from 'lucide-react'
import { AgentStatusPanel } from '../components/classroom/AgentStatusPanel'
import { AgentAvatar } from '../components/classroom/AgentAvatar'
import { MessageList } from '../components/classroom/MessageList'
import { QuestionInput } from '../components/classroom/QuestionInput'
import { AgentComposer } from '../components/discussion/AgentComposer'
import { NewDiscussionDialog } from '../components/discussion/NewDiscussionDialog'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogTitle } from '../components/ui/dialog'
import { Input } from '../components/ui/input'
import { Skeleton } from '../components/ui/skeleton'
import { cn } from '../lib/utils'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import { selectIsRunning, useClassroomStore } from '../store/classroom'
import type { ConversationSummary } from '../types/classroom'
import type { CourseSummary } from '../types/user'

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/**
 * 自由讨论：左侧讨论历史，中间多智能体讨论，右侧 Agent 组合与上下文。
 * 与智播课堂共享协作引擎，但强调自主选择、灵活组合与开放交流。
 */
export function DiscussionsPage() {
  const user = useAuth((state) => state.user)
  const agents = useClassroomStore((state) => state.agents)
  const conversations = useClassroomStore((state) => state.conversations)
  const activeConversation = useClassroomStore((state) => state.activeConversation)
  const selectedAgentIds = useClassroomStore((state) => state.selectedAgentIds)
  const loading = useClassroomStore((state) => state.loading)
  const error = useClassroomStore((state) => state.error)
  const clearError = useClassroomStore((state) => state.clearError)
  const bootstrap = useClassroomStore((state) => state.bootstrap)
  const openConversation = useClassroomStore((state) => state.openConversation)
  const closeConversation = useClassroomStore((state) => state.closeConversation)
  const removeConversation = useClassroomStore((state) => state.removeConversation)
  const toggleAgent = useClassroomStore((state) => state.toggleAgent)
  const setParticipatingAgents = useClassroomStore((state) => state.setParticipatingAgents)
  const agentStatuses = useClassroomStore((state) => state.agentStatuses)
  const isRunning = useClassroomStore(selectIsRunning)

  const [courses, setCourses] = useState<CourseSummary[]>([])
  const [search, setSearch] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [agentsOpen, setAgentsOpen] = useState(false)
  const [comboError, setComboError] = useState<string | null>(null)
  const [createSeed, setCreateSeed] = useState<{ agents?: string[]; courseId?: string } | null>(
    null,
  )

  useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  useEffect(() => {
    let cancelled = false
    api
      .listCourses()
      .then((list) => {
        if (!cancelled) setCourses(list)
      })
      .catch(() => {
        /* 课程信息为增强上下文，加载失败不打断讨论 */
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    return () => closeConversation()
  }, [closeConversation])

  // 支持从 Agent 中心（agents）、课程空间（course）、首页（new / conversation）带上下文进入。
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const conversationParam = params.get('conversation')
    const agentsParam = params.get('agents')
    const courseParam = params.get('course')
    const newParam = params.get('new')
    if (conversationParam) {
      window.history.replaceState({}, '', '/discussions')
      void openConversation(conversationParam).catch(() => undefined)
      return
    }
    if (!newParam && !agentsParam && !courseParam) return
    setCreateSeed({
      agents: agentsParam ? agentsParam.split(',').filter(Boolean) : undefined,
      courseId: courseParam ?? undefined,
    })
    setCreateOpen(true)
    window.history.replaceState({}, '', '/discussions')
  }, [openConversation])

  const discussions = useMemo(() => {
    const keyword = search.trim().toLowerCase()
    if (!keyword) return conversations
    return conversations.filter(
      (item) =>
        item.title.toLowerCase().includes(keyword) ||
        (item.topic ?? '').toLowerCase().includes(keyword) ||
        (item.last_message ?? '').toLowerCase().includes(keyword),
    )
  }, [conversations, search])

  const participants = useMemo(
    () => agents.filter((agent) => selectedAgentIds.includes(agent.id)),
    [agents, selectedAgentIds],
  )
  const activeCourse = useMemo(
    () => courses.find((item) => item.id === activeConversation?.course_id) ?? null,
    [courses, activeConversation?.course_id],
  )

  const toggleDiscussionAgent = (agentId: string) => {
    if (isRunning) {
      setComboError('讨论进行中，暂不能调整参与 Agent')
      return
    }
    if (!selectedAgentIds.includes(agentId) && selectedAgentIds.length >= 3) {
      setComboError('当前最多支持 3 位 Agent 同时参与')
      return
    }
    setComboError(null)
    void toggleAgent(agentId)
  }

  const deleteDiscussion = async (conversation: ConversationSummary) => {
    if (!window.confirm(`确定删除讨论「${conversation.title}」？删除后无法恢复。`)) return
    await removeConversation(conversation.id)
  }

  const historyBody = (onNavigate?: () => void) => (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="shrink-0 space-y-2 border-b border-border px-3 py-2.5">
        <Button className="w-full" size="sm" onClick={() => setCreateOpen(true)}>
          <Plus className="h-3.5 w-3.5" />
          发起讨论
        </Button>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="搜索历史讨论"
            aria-label="搜索历史讨论"
            className="h-8 pl-8 text-xs"
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2 scrollbar-thin">
        {loading ? (
          [0, 1, 2, 3].map((index) => <Skeleton key={index} className="h-[74px] rounded-lg" />)
        ) : discussions.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-[11px] leading-5 text-muted-foreground">
            {conversations.length === 0
              ? '还没有讨论记录，点击上方发起第一场多智能体讨论。'
              : '没有匹配的历史讨论。'}
          </p>
        ) : (
          discussions.map((conversation) => {
            const active = conversation.id === activeConversation?.id
            return (
              <div
                key={conversation.id}
                role="button"
                tabIndex={0}
                onClick={() => {
                  void openConversation(conversation.id)
                  onNavigate?.()
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    void openConversation(conversation.id)
                    onNavigate?.()
                  }
                }}
                className={cn(
                  'group cursor-pointer rounded-lg border px-2.5 py-2 transition-colors',
                  active
                    ? 'border-border bg-muted'
                    : 'border-transparent hover:border-border hover:bg-muted/40',
                )}
              >
                <div className="flex items-start gap-1.5">
                  <p className="min-w-0 flex-1 truncate text-xs font-medium text-foreground">
                    {conversation.title}
                  </p>
                  <button
                    type="button"
                    aria-label="删除讨论"
                    title="删除讨论"
                    onClick={(event) => {
                      event.stopPropagation()
                      void deleteDiscussion(conversation)
                    }}
                    className="shrink-0 rounded p-0.5 text-muted-foreground/60 opacity-0 transition-colors hover:bg-danger/10 hover:text-danger focus:opacity-100 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
                {conversation.topic ? (
                  <span className="mt-1 inline-flex rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                    {conversation.topic}
                  </span>
                ) : null}
                {conversation.last_message ? (
                  <p className="mt-1 line-clamp-1 text-[10px] leading-4 text-muted-foreground">
                    {conversation.last_message}
                  </p>
                ) : null}
                <div className="mt-1.5 flex items-center justify-between gap-2">
                  <span className="flex -space-x-1">
                    {agents
                      .filter((agent) => conversation.selected_agent_ids.includes(agent.id))
                      .slice(0, 3)
                      .map((agent) => (
                        <AgentAvatar key={agent.id} agent={agent} size="xs" />
                      ))}
                  </span>
                  <span className="flex items-center gap-1 text-[10px] text-muted-foreground">
                    <Clock3 className="h-2.5 w-2.5" />
                    {formatTime(conversation.updated_at)}
                  </span>
                </div>
              </div>
            )
          })
        )}
      </div>

      <p className="shrink-0 border-t border-border px-3 py-2 text-[10px] text-muted-foreground">
        共 {discussions.length} 个讨论 · 仅显示我发起的会话
      </p>
    </div>
  )

  const composerHint = activeConversation
    ? isRunning
      ? '讨论进行中，暂不能调整参与 Agent'
      : undefined
    : '先发起或选择一个讨论后即可调整参与 Agent'

  return (
    <WorkspaceShell
      title="自由讨论"
      description="自主选择主题与 Agent，围绕问题展开多智能体讨论；讨论记录可随时继续。"
      action={
        <Button onClick={() => setCreateOpen(true)}>
          <MessageSquarePlus className="h-4 w-4" />
          发起讨论
        </Button>
      }
    >
      {error ? (
        <div className="mb-3 flex items-start gap-2 rounded-md border border-danger/20 bg-danger/10 px-3 py-2 text-[11px] leading-5 text-danger">
          <span className="flex-1">{error}</span>
          <button
            type="button"
            onClick={clearError}
            className="shrink-0 rounded px-1 hover:bg-danger/10"
            aria-label="关闭提示"
          >
            关闭
          </button>
        </div>
      ) : null}

      <div className="grid min-h-[560px] gap-4 xl:h-[calc(100dvh-13.5rem)] xl:grid-cols-[248px_minmax(0,1fr)_284px]">
        <aside className="hidden min-h-0 flex-col overflow-hidden rounded-lg border border-border bg-card shadow-card xl:flex">
          {historyBody()}
        </aside>

        <section className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-border bg-card shadow-card">
          <div className="flex shrink-0 items-start gap-2 border-b border-border px-3 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <h2 className="truncate text-[13px] font-semibold leading-5 tracking-title">
                  {activeConversation?.title ?? '自由讨论'}
                </h2>
                {activeConversation?.topic ? (
                  <Badge variant="default">{activeConversation.topic}</Badge>
                ) : null}
              </div>
              <p className="mt-0.5 truncate text-[11px] leading-4 text-muted-foreground">
                {activeConversation
                  ? `${participants.length} 位参与 Agent${
                      activeCourse ? ` · ${activeCourse.name}` : ''
                    }`
                  : '从左栏选择历史讨论，或发起一场新的讨论'}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1 xl:hidden">
              <Button variant="outline" size="xs" onClick={() => setHistoryOpen(true)}>
                <History className="h-3 w-3" />
                历史
              </Button>
              <Button variant="outline" size="xs" onClick={() => setAgentsOpen(true)}>
                <Bot className="h-3 w-3" />
                Agent
              </Button>
            </div>
            <div className="hidden shrink-0 -space-x-1.5 xl:flex">
              {participants.map((agent) => (
                <AgentAvatar key={agent.id} agent={agent} size="sm" />
              ))}
            </div>
          </div>

          <MessageList
            onNewConversation={() => setCreateOpen(true)}
            variant="discussion"
            emptyHint="选择参与 Agent 后，在下方输入问题即可开始讨论。"
          />
          <QuestionInput variant="discussion" />
        </section>

        <aside className="hidden min-h-0 flex-col gap-3 overflow-y-auto pr-0.5 scrollbar-thin xl:flex">
          <section className="rounded-lg border border-border bg-card p-3 shadow-card">
            <AgentComposer
              agents={agents}
              selectedIds={selectedAgentIds}
              onToggle={toggleDiscussionAgent}
              onSelectMany={(ids) => {
                if (!activeConversation || isRunning) return
                if (ids.length === 0) {
                  setComboError('讨论至少需要保留 1 位 Agent')
                  return
                }
                setComboError(null)
                void setParticipatingAgents(ids)
              }}
              disabled={!activeConversation || isRunning}
              disabledHint={composerHint}
              footerHint="调整后立即生效，下一轮提问由新的组合参与。"
              liveStatuses={agentStatuses}
            />
            {comboError ? (
              <p className="mt-2 text-[10px] leading-4 text-danger">{comboError}</p>
            ) : null}
          </section>

          {activeConversation ? <AgentStatusPanel title="讨论状态" /> : null}

          <section className="rounded-lg border border-border bg-card p-3 shadow-card">
            <h3 className="text-xs font-semibold text-muted-foreground">讨论上下文</h3>
            <dl className="mt-2 space-y-1.5 text-[11px]">
              <div className="flex items-start justify-between gap-3">
                <dt className="text-muted-foreground">讨论主题</dt>
                <dd className="text-right font-medium">{activeConversation?.topic ?? '未设置'}</dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-muted-foreground">关联课程</dt>
                <dd className="text-right font-medium">{activeCourse?.name ?? '未关联'}</dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-muted-foreground">发起时间</dt>
                <dd className="text-right font-medium">
                  {activeConversation ? formatTime(activeConversation.created_at) : '—'}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-muted-foreground">最后更新</dt>
                <dd className="text-right font-medium">
                  {activeConversation ? formatTime(activeConversation.updated_at) : '—'}
                </dd>
              </div>
            </dl>
            <p className="mt-2 flex items-start gap-1 rounded-md bg-muted/50 px-2 py-1.5 text-[10px] leading-4 text-muted-foreground">
              <BookOpen className="mt-0.5 h-3 w-3 shrink-0" />
              个人学习数据由 Agent 在讨论中按当前账号权限实时检索，无权访问的数据不会被读取。
            </p>
          </section>
        </aside>
      </div>

      <Dialog open={historyOpen} onOpenChange={setHistoryOpen}>
        <DialogContent className="left-1/2 top-1/2 flex h-[80vh] w-[calc(100vw-2rem)] max-w-sm -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-lg p-0 shadow-pop">
          <div className="shrink-0 border-b border-border px-4 py-3">
            <DialogTitle>讨论历史</DialogTitle>
          </div>
          {historyBody(() => setHistoryOpen(false))}
        </DialogContent>
      </Dialog>

      <Dialog open={agentsOpen} onOpenChange={setAgentsOpen}>
        <DialogContent className="left-1/2 top-1/2 flex max-h-[82vh] w-[calc(100vw-2rem)] max-w-sm -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-lg p-0 shadow-pop">
          <div className="shrink-0 border-b border-border px-4 py-3">
            <DialogTitle>参与 Agent</DialogTitle>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-4 scrollbar-thin">
            <AgentComposer
              agents={agents}
              selectedIds={selectedAgentIds}
              onToggle={toggleDiscussionAgent}
              disabled={!activeConversation || isRunning}
              disabledHint={composerHint}
              liveStatuses={agentStatuses}
            />
            {comboError ? (
              <p className="mt-2 text-[10px] leading-4 text-danger">{comboError}</p>
            ) : null}
          </div>
        </DialogContent>
      </Dialog>

      <NewDiscussionDialog
        open={createOpen}
        onOpenChange={(open) => {
          setCreateOpen(open)
          if (!open) setCreateSeed(null)
        }}
        agents={agents}
        courses={courses}
        role={user?.role ?? 'student'}
        initialAgentIds={createSeed?.agents}
        initialCourseId={createSeed?.courseId}
      />
    </WorkspaceShell>
  )
}
