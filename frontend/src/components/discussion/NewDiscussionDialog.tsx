import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Compass,
  GraduationCap,
  HelpCircle,
  MessagesSquare,
  Sparkles,
  Target,
  Users,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { useClassroomStore } from '../../store/classroom'
import type { AgentSummary } from '../../types/classroom'
import type { CourseSummary } from '../../types/user'
import { AgentComposer } from './AgentComposer'
import { AgentAvatar } from '../classroom/AgentAvatar'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../ui/dialog'
import { Field, Select, Textarea } from '../ui/input'

interface TopicOption {
  label: string
  description: string
  icon: ReactNode
}

const STUDENT_TOPICS: TopicOption[] = [
  { label: '个人学情分析', description: '结合我的学习记录，分析掌握情况与薄弱环节', icon: <Target className="h-4 w-4" /> },
  { label: '课程知识讨论', description: '围绕课程知识展开多智能体讨论', icon: <BookOpen className="h-4 w-4" /> },
  { label: '学习困惑解答', description: '针对具体困惑，获得多角度解释', icon: <HelpCircle className="h-4 w-4" /> },
  { label: '学习方法交流', description: '讨论学习策略、复习计划与时间安排', icon: <Compass className="h-4 w-4" /> },
  { label: '专业问题探究', description: '深入专业问题，检索专业知识库', icon: <GraduationCap className="h-4 w-4" /> },
  { label: '开放讨论', description: '自定主题，自由交流', icon: <Sparkles className="h-4 w-4" /> },
]

const TEACHER_TOPICS: TopicOption[] = [
  { label: '课程学情分析', description: '基于课程学习数据，分析班级整体情况', icon: <Target className="h-4 w-4" /> },
  { label: '班级共性问题', description: '识别班级普遍存在的学习问题', icon: <Users className="h-4 w-4" /> },
  { label: '学生差异分析', description: '比较不同学生群体的学习表现', icon: <Compass className="h-4 w-4" /> },
  { label: '知识点掌握情况', description: '聚焦具体知识点的掌握与常见错误', icon: <BookOpen className="h-4 w-4" /> },
  { label: '教学策略研讨', description: '研讨教学设计、课堂组织与改进策略', icon: <Sparkles className="h-4 w-4" /> },
  { label: '开放讨论', description: '自定主题，自由交流', icon: <GraduationCap className="h-4 w-4" /> },
]

const STEPS = ['选择主题', '讨论上下文', 'Agent 组合', '开始提问']

const MAX_AGENTS = 3

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

/**
 * 自由讨论创建流程：主题 → 上下文 → Agent 组合 → 提问并开始。
 * 所有能力均基于后端真实接口，不提供未实现的配置项。
 */
export function NewDiscussionDialog({
  open,
  onOpenChange,
  agents,
  courses,
  role,
  initialAgentIds,
  initialCourseId,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  agents: AgentSummary[]
  courses: CourseSummary[]
  role: string
  initialAgentIds?: string[]
  initialCourseId?: string
}) {
  const startConversation = useClassroomStore((state) => state.startConversation)
  const sendMessage = useClassroomStore((state) => state.sendMessage)

  const topics = role === 'teacher' ? TEACHER_TOPICS : STUDENT_TOPICS
  const [step, setStep] = useState(1)
  const [topic, setTopic] = useState('')
  const [courseId, setCourseId] = useState('')
  const [background, setBackground] = useState('')
  const [agentIds, setAgentIds] = useState<string[]>([])
  const [question, setQuestion] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setStep(1)
    setTopic('')
    setCourseId(initialCourseId ?? '')
    setBackground('')
    const preferred = initialAgentIds?.length
      ? agents.filter((agent) => initialAgentIds.includes(agent.id)).map((agent) => agent.id)
      : []
    setAgentIds(
      preferred.length > 0 ? preferred : agents.slice(0, MAX_AGENTS).map((agent) => agent.id),
    )
    setQuestion('')
    setError(null)
    setSubmitting(false)
  }, [open, agents, initialAgentIds, initialCourseId])

  const selectedAgents = useMemo(
    () => agents.filter((agent) => agentIds.includes(agent.id)),
    [agents, agentIds],
  )
  const course = useMemo(
    () => courses.find((item) => item.id === courseId) ?? null,
    [courses, courseId],
  )

  const toggleAgent = (agentId: string) => {
    setError(null)
    setAgentIds((current) => {
      if (current.includes(agentId)) {
        if (current.length === 1) {
          setError('讨论至少需要保留 1 位 Agent')
          return current
        }
        return current.filter((item) => item !== agentId)
      }
      if (current.length >= MAX_AGENTS) {
        setError(`当前最多支持 ${MAX_AGENTS} 位 Agent 同时参与`)
        return current
      }
      return [...current, agentId]
    })
  }

  const canNext =
    step === 1
      ? !!topic
      : step === 3
        ? agentIds.length > 0
        : step === 4
          ? question.trim().length > 0
          : true

  const submit = async () => {
    const text = question.trim()
    if (!text || agentIds.length === 0 || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const content = background.trim()
        ? `背景：${background.trim()}\n\n问题：${text}`
        : text
      const title = text.replace(/\s+/g, ' ').slice(0, 40)
      await startConversation(agentIds, title, courseId || undefined, topic)
      await sendMessage(content)
      onOpenChange(false)
    } catch (err) {
      setError(errorText(err, '讨论创建失败'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="left-1/2 top-1/2 flex max-h-[88vh] w-[calc(100vw-2rem)] max-w-[680px] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl p-0 shadow-pop">
        <div className="shrink-0 border-b border-border px-5 py-4">
          <DialogTitle>发起自由讨论</DialogTitle>
          <DialogDescription className="mt-1">
            选择讨论主题与参与 Agent，直接向多智能体提出你的问题。
          </DialogDescription>
          <ol className="mt-4 flex items-center gap-1">
            {STEPS.map((label, index) => {
              const id = index + 1
              const active = step === id
              const done = step > id
              return (
                <li key={label} className="flex min-w-0 flex-1 items-center gap-1">
                  <span
                    className={cn(
                      'flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold',
                      active
                        ? 'border-primary bg-primary text-primary-foreground'
                        : done
                          ? 'border-primary/30 bg-primary-soft text-primary'
                          : 'border-border bg-card text-muted-foreground',
                    )}
                  >
                    {done ? <MessagesSquare className="h-2.5 w-2.5" /> : id}
                  </span>
                  <span
                    className={cn(
                      'truncate text-[11px]',
                      active ? 'font-medium text-foreground' : 'text-muted-foreground',
                    )}
                  >
                    {label}
                  </span>
                  {index < STEPS.length - 1 ? (
                    <span className="mx-1 hidden h-px flex-1 bg-border sm:block" />
                  ) : null}
                </li>
              )
            })}
          </ol>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4 scrollbar-thin">
          {error ? (
            <p className="rounded-md border border-danger/20 bg-danger/10 px-2.5 py-2 text-[11px] leading-5 text-danger">
              {error}
            </p>
          ) : null}

          {step === 1 ? (
            <div className="grid gap-2 sm:grid-cols-2">
              {topics.map((item) => {
                const selected = item.label === topic
                return (
                  <button
                    key={item.label}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setTopic(item.label)}
                    className={cn(
                      'flex items-start gap-2.5 rounded-lg border p-3 text-left transition-colors',
                      selected
                        ? 'border-primary/30 bg-primary-soft/50'
                        : 'border-border bg-card hover:border-input hover:bg-muted/40',
                    )}
                  >
                    <span
                      className={cn(
                        'flex h-8 w-8 shrink-0 items-center justify-center rounded-md',
                        selected ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground',
                      )}
                    >
                      {item.icon}
                    </span>
                    <span className="min-w-0">
                      <span className="block text-[13px] font-medium">{item.label}</span>
                      <span className="mt-0.5 block text-[11px] leading-5 text-muted-foreground">
                        {item.description}
                      </span>
                    </span>
                  </button>
                )
              })}
            </div>
          ) : null}

          {step === 2 ? (
            <div className="space-y-4">
              <Field
                label="关联课程（可选）"
                hint="关联后 Agent 可检索该课程知识与课件，并按课程记录学习事件"
              >
                <Select value={courseId} onChange={(event) => setCourseId(event.target.value)}>
                  <option value="">不关联课程</option>
                  {courses.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}（{item.term}）
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label="背景说明（可选）"
                hint="会作为提问的背景一并发送给参与的 Agent"
              >
                <Textarea
                  value={background}
                  rows={3}
                  maxLength={600}
                  placeholder="例如：我最近在需求弹性这部分做题错误较多，希望先补基础概念。"
                  onChange={(event) => setBackground(event.target.value)}
                />
              </Field>
              <p className="rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                个人学习数据由 Agent 在讨论中按当前账号权限实时检索，无需在此选择；无权访问的数据不会被读取。
              </p>
            </div>
          ) : null}

          {step === 3 ? (
            <AgentComposer
              agents={agents}
              selectedIds={agentIds}
              onToggle={toggleAgent}
              onSelectMany={(ids) => {
                if (ids.length === 0) {
                  setError('讨论至少需要保留 1 位 Agent')
                  return
                }
                setAgentIds(ids)
              }}
              max={MAX_AGENTS}
            />
          ) : null}

          {step === 4 ? (
            <div className="space-y-4">
              <Field label="你的问题" hint="描述越具体，多智能体的讨论越有针对性">
                <Textarea
                  value={question}
                  rows={5}
                  maxLength={4000}
                  autoFocus
                  placeholder="例如：为什么需求价格弹性在生活必需品和奢侈品之间差异这么大？"
                  onChange={(event) => setQuestion(event.target.value)}
                />
              </Field>

              <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-3">
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="text-muted-foreground">讨论主题</span>
                  <Badge variant="default">{topic}</Badge>
                  <span className="text-muted-foreground">关联课程</span>
                  <span className="font-medium">{course ? course.name : '不关联'}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {selectedAgents.map((agent) => (
                    <span
                      key={agent.id}
                      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card py-0.5 pl-0.5 pr-2 text-[11px]"
                    >
                      <AgentAvatar agent={agent} size="xs" />
                      <span className="font-medium">{agent.name}</span>
                      <span className="text-muted-foreground">{agent.role_label}</span>
                    </span>
                  ))}
                </div>
              </div>

              <p className="rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                点击「开始讨论」后问题会立即发送，多位 Agent 将按真实调度依次发言，可随时停止生成。
              </p>
            </div>
          ) : null}
        </div>

        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-border px-5 py-3">
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={step === 1 || submitting}
              onClick={() => setStep((value) => Math.max(1, value - 1))}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              上一步
            </Button>
            {step < 4 ? (
              <Button size="sm" disabled={!canNext} onClick={() => setStep((value) => value + 1)}>
                下一步
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            ) : (
              <Button size="sm" disabled={!canNext || submitting} onClick={() => void submit()}>
                <MessagesSquare className="h-3.5 w-3.5" />
                {submitting ? '正在发起…' : '开始讨论'}
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
