import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleAlert,
  FileUp,
  Loader2,
  MonitorPlay,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { navigate } from '../../lib/router'
import { api } from '../../services/api'
import type { AgentSummary } from '../../types/classroom'
import type { PresentationSummary } from '../../types/presentation'
import type { CourseSummary } from '../../types/user'
import { AgentAvatar } from './AgentAvatar'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../ui/dialog'
import { Field, Input, Select } from '../ui/input'

const STEPS = [
  { id: 1, label: '基本信息' },
  { id: 2, label: 'Agent 组合' },
  { id: 3, label: '课堂内容' },
  { id: 4, label: '确认创建' },
] as const

/** 后端讨论参与者上限为 3，课堂组合沿用同一限制。 */
const MAX_CLASSROOM_AGENTS = 3

const RENDER_STATUS_LABELS: Record<string, string> = {
  pending: '待渲染',
  rendering: '渲染中',
  ready: '已渲染',
  partial: '部分就绪',
  failed: '渲染失败',
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

/**
 * 四步创建智播课堂：基本信息 → Agent 组合 → 课堂内容 → 确认。
 * Agent 组合与课件均为后端真实能力，创建成功后课堂立即开始。
 */
export function CreateClassroomDialog({
  open,
  onOpenChange,
  courses,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  courses: CourseSummary[]
  onCreated?: () => void | Promise<void>
}) {
  const [step, setStep] = useState<number>(1)
  const [agents, setAgents] = useState<AgentSummary[]>([])
  const [courseId, setCourseId] = useState('')
  const [title, setTitle] = useState('')
  const [navigationMode, setNavigationMode] = useState<'synchronized' | 'independent'>(
    'synchronized',
  )
  const [selectedAgentIds, setSelectedAgentIds] = useState<string[]>([])
  const [presentations, setPresentations] = useState<PresentationSummary[]>([])
  const [presentationsLoading, setPresentationsLoading] = useState(false)
  const [presentationId, setPresentationId] = useState('')
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadTitle, setUploadTitle] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setStep(1)
    setCourseId(courses[0]?.id ?? '')
    setTitle('')
    setPresentationId('')
    setPresentations([])
    setUploadFile(null)
    setUploadTitle('')
    setError(null)
    setSubmitting(false)
    let cancelled = false
    api
      .listAgents()
      .then((list) => {
        if (cancelled) return
        setAgents(list)
        setSelectedAgentIds(list.slice(0, MAX_CLASSROOM_AGENTS).map((agent) => agent.id))
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(errorText(err, 'Agent 配置加载失败'))
      })
    return () => {
      cancelled = true
    }
  }, [open, courses])

  useEffect(() => {
    if (!open || !courseId) {
      setPresentations([])
      return
    }
    let cancelled = false
    setPresentationsLoading(true)
    api
      .listPresentations(courseId)
      .then((list) => {
        if (!cancelled) setPresentations(list)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(errorText(err, '课件列表加载失败'))
      })
      .finally(() => {
        if (!cancelled) setPresentationsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, courseId])

  const course = useMemo(
    () => courses.find((item) => item.id === courseId) ?? null,
    [courses, courseId],
  )
  const selectedPresentation = useMemo(
    () => presentations.find((item) => item.id === presentationId) ?? null,
    [presentations, presentationId],
  )
  const selectedAgents = useMemo(
    () => agents.filter((agent) => selectedAgentIds.includes(agent.id)),
    [agents, selectedAgentIds],
  )

  const toggleAgent = (agentId: string) => {
    setError(null)
    setSelectedAgentIds((current) => {
      if (current.includes(agentId)) {
        if (current.length === 1) {
          setError('课堂至少需要保留 1 个 Agent')
          return current
        }
        return current.filter((item) => item !== agentId)
      }
      if (current.length >= MAX_CLASSROOM_AGENTS) {
        setError(`当前后端最多支持 ${MAX_CLASSROOM_AGENTS} 位课堂 Agent`)
        return current
      }
      return [...current, agentId]
    })
  }

  const upload = async () => {
    if (!uploadFile || !courseId || uploading) return
    setUploading(true)
    setUploadProgress(null)
    setError(null)
    try {
      const summary = await api.uploadPresentation(
        courseId,
        { file: uploadFile, title: uploadTitle.trim() || undefined },
        (percent) => setUploadProgress(percent),
      )
      const detail = await api.renderPresentation(summary.id)
      setPresentations(await api.listPresentations(courseId))
      setPresentationId(summary.id)
      setUploadFile(null)
      setUploadTitle('')
      if (detail.render_status === 'failed') {
        if (detail.render_error) {
          console.warn('[presentation] render failed', {
            presentation: detail.title,
            error: detail.render_error,
          })
        }
        setError('该课件处理失败，请重新上传或稍后重试。')
      }
    } catch (err) {
      setError(errorText(err, '课件上传失败'))
      setPresentations(await api.listPresentations(courseId).catch(() => []))
    } finally {
      setUploading(false)
      setUploadProgress(null)
    }
  }

  const canNext =
    step === 1
      ? !!courseId
      : step === 2
        ? selectedAgentIds.length > 0
        : step === 3
          ? !!selectedPresentation &&
            selectedPresentation.status === 'ready' &&
            selectedPresentation.slide_count > 0
          : true

  const submit = async () => {
    if (!courseId || !presentationId || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const created = await api.createSession(courseId, {
        presentation_id: presentationId,
        title: title.trim() || undefined,
        agent_ids: selectedAgentIds,
        navigation_mode: navigationMode,
      })
      onOpenChange(false)
      await onCreated?.()
      navigate(`/courses/${created.course_id}/sessions/${created.id}`)
    } catch (err) {
      setError(errorText(err, '课堂创建失败'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="left-1/2 top-1/2 flex max-h-[88vh] w-[calc(100vw-2rem)] max-w-[680px] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl p-0 shadow-pop">
        <div className="shrink-0 border-b border-border px-5 py-4">
          <DialogTitle>创建智播课堂</DialogTitle>
          <DialogDescription className="mt-1">
            配置课堂信息、Agent 组合与课件，创建后课堂立即开始并生成邀请码。
          </DialogDescription>
          <ol className="mt-4 flex items-center gap-1">
            {STEPS.map((item, index) => {
              const active = step === item.id
              const done = step > item.id
              return (
                <li key={item.id} className="flex min-w-0 flex-1 items-center gap-1">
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
                    {done ? <Check className="h-3 w-3" /> : item.id}
                  </span>
                  <span
                    className={cn(
                      'truncate text-[11px]',
                      active ? 'font-medium text-foreground' : 'text-muted-foreground',
                    )}
                  >
                    {item.label}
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
            <p className="flex items-start gap-1.5 rounded-md border border-danger/20 bg-danger/10 px-2.5 py-2 text-[11px] leading-5 text-danger">
              <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="flex-1">{error}</span>
            </p>
          ) : null}

          {step === 1 ? (
            <div className="space-y-4">
              <Field label="关联课程" hint="智播课堂必须依托教师本人的课程开课">
                <Select value={courseId} onChange={(event) => setCourseId(event.target.value)}>
                  <option value="">请选择课程</option>
                  {courses.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}（{item.term} · {item.class_name ?? '未设置班级'}）
                    </option>
                  ))}
                </Select>
              </Field>
              {courses.length === 0 ? (
                <p className="rounded-md border border-dashed border-border px-3 py-4 text-center text-[11px] text-muted-foreground">
                  还没有可用课程，请先在课程空间创建课程。
                </p>
              ) : null}
              <Field
                label="课堂名称（可选）"
                hint={`留空时使用「${selectedPresentation?.title ?? '课件标题'} 实时课堂」`}
              >
                <Input
                  value={title}
                  maxLength={200}
                  placeholder="例如：需求弹性课堂研讨"
                  onChange={(event) => setTitle(event.target.value)}
                />
              </Field>
              <div>
                <p className="text-xs font-medium text-foreground/80">PPT 翻页方式</p>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {[
                    {
                      value: 'synchronized' as const,
                      label: '实时同步',
                      hint: '教师控制 PPT 翻页，学生自动跟随教师当前页面。',
                    },
                    {
                      value: 'independent' as const,
                      label: '自由翻页',
                      hint: '学生可以独立浏览 PPT，不受教师翻页影响。',
                    },
                  ].map((option) => (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => setNavigationMode(option.value)}
                      className={cn(
                        'rounded-lg border p-3 text-left transition-colors',
                        navigationMode === option.value
                          ? 'border-primary/50 bg-primary-soft'
                          : 'border-border bg-card hover:border-input',
                      )}
                    >
                      <span className="flex items-center justify-between text-xs font-medium">
                        {option.label}
                        {navigationMode === option.value ? (
                          <span className="text-[10px] text-primary">默认</span>
                        ) : null}
                      </span>
                      <span className="mt-1 block text-[11px] leading-5 text-muted-foreground">
                        {option.hint}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
              <p className="rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                课堂说明字段后端尚未提供，本轮不新增该配置项。
              </p>
            </div>
          ) : null}

          {step === 2 ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-medium text-foreground/80">选择参与课堂的 Agent</p>
                <span className="text-[11px] text-muted-foreground">
                  {selectedAgentIds.length}/{Math.min(agents.length, MAX_CLASSROOM_AGENTS)} 已选择
                </span>
              </div>
              <div className="space-y-2">
                {agents.map((agent) => {
                  const selected = selectedAgentIds.includes(agent.id)
                  return (
                    <button
                      key={agent.id}
                      type="button"
                      onClick={() => toggleAgent(agent.id)}
                      aria-pressed={selected}
                      className={cn(
                        'flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors',
                        selected
                          ? 'border-primary/30 bg-primary-soft/50'
                          : 'border-border bg-card hover:border-input hover:bg-muted/40',
                      )}
                    >
                      <AgentAvatar agent={agent} size="md" />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[13px] font-medium">{agent.name}</span>
                          <span className="rounded-full border border-border bg-card px-1.5 py-0.5 text-[10px] text-muted-foreground">
                            {agent.role_label}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
                          {agent.short_description}
                        </p>
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {agent.personality_tags.slice(0, 3).map((tag) => (
                            <span
                              key={tag}
                              className="rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground"
                            >
                              {tag}
                            </span>
                          ))}
                        </div>
                      </div>
                      <span
                        className={cn(
                          'mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border',
                          selected
                            ? 'border-primary bg-primary text-primary-foreground'
                            : 'border-border bg-card text-transparent',
                        )}
                      >
                        <Check className="h-3 w-3" />
                      </span>
                    </button>
                  )
                })}
              </div>
              <p className="rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                课堂职责由 Agent 自身角色定义，后端暂不支持自定义职责；组合创建后学生端只读。
              </p>
            </div>
          ) : null}

          {step === 3 ? (
            <div className="space-y-4">
              <div>
                <p className="mb-2 text-xs font-medium text-foreground/80">选择课程课件</p>
                {presentationsLoading ? (
                  <p className="rounded-md border border-dashed border-border px-3 py-6 text-center text-[11px] text-muted-foreground">
                    课件加载中…
                  </p>
                ) : presentations.length === 0 ? (
                  <p className="rounded-md border border-dashed border-border px-3 py-6 text-center text-[11px] text-muted-foreground">
                    该课程还没有课件，可在下方上传。
                  </p>
                ) : (
                  <div className="space-y-2">
                    {presentations.map((item) => {
                      const usable = item.status === 'ready' && item.slide_count > 0
                      const selected = item.id === presentationId
                      return (
                        <button
                          key={item.id}
                          type="button"
                          disabled={!usable}
                          onClick={() => setPresentationId(item.id)}
                          className={cn(
                            'flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors',
                            selected
                              ? 'border-primary/30 bg-primary-soft/50'
                              : 'border-border bg-card hover:border-input hover:bg-muted/40',
                            !usable && 'cursor-not-allowed opacity-60 hover:border-border hover:bg-card',
                          )}
                        >
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary-soft text-primary">
                            <MonitorPlay className="h-4 w-4" />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[13px] font-medium">{item.title}</span>
                            <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">
                              {item.slide_count} 页 · {RENDER_STATUS_LABELS[item.render_status] ?? item.render_status}
                              {usable ? '' : ' · 解析或渲染完成后才能开课'}
                            </span>
                          </span>
                          {usable ? (
                            <Badge variant={selected ? 'default' : 'outline'}>
                              {selected ? '已选择' : '可选'}
                            </Badge>
                          ) : (
                            <Badge variant="warning">不可用</Badge>
                          )}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>

              <div className="rounded-lg border border-border bg-muted/30 p-3">
                <p className="flex items-center gap-1.5 text-xs font-medium text-foreground/80">
                  <FileUp className="h-3.5 w-3.5" />
                  上传新课件
                </p>
                <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
                  <Field label="课件标题">
                    <Input
                      value={uploadTitle}
                      onChange={(event) => setUploadTitle(event.target.value)}
                      placeholder="留空时使用文件名"
                    />
                  </Field>
                  <Field label="PPTX 文件">
                    <Input
                      type="file"
                      accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation"
                      onChange={(event) => setUploadFile(event.target.files?.[0] ?? null)}
                    />
                  </Field>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={!uploadFile || uploading}
                    onClick={() => void upload()}
                  >
                    {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
                    {uploading ? '处理中…' : '上传并渲染'}
                  </Button>
                </div>
                {uploading ? (
                  <div className="mt-2 space-y-1">
                    <div className="flex justify-between text-[11px] text-muted-foreground">
                      <span>正在上传并解析课件</span>
                      <span>{uploadProgress === null ? '—' : `${uploadProgress}%`}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-primary transition-[width]"
                        style={{ width: `${uploadProgress ?? 0}%` }}
                      />
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}

          {step === 4 ? (
            <div className="space-y-3">
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-[11px] text-muted-foreground">关联课程</p>
                <p className="mt-0.5 text-[13px] font-medium">
                  {course ? `${course.name} · ${course.term} · ${course.class_name ?? '未设置班级'}` : '未选择'}
                </p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-[11px] text-muted-foreground">课堂名称</p>
                <p className="mt-0.5 text-[13px] font-medium">
                  {title.trim() || `${selectedPresentation?.title ?? '课件'} 实时课堂`}
                </p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-[11px] text-muted-foreground">课堂 Agent 组合</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2">
                  {selectedAgents.map((agent) => (
                    <span
                      key={agent.id}
                      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/50 py-0.5 pl-0.5 pr-2 text-[11px]"
                    >
                      <AgentAvatar agent={agent} size="xs" />
                      <span className="font-medium">{agent.name}</span>
                      <span className="text-muted-foreground">{agent.role_label}</span>
                    </span>
                  ))}
                </div>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-[11px] text-muted-foreground">课堂课件</p>
                <p className="mt-0.5 text-[13px] font-medium">
                  {selectedPresentation
                    ? `${selectedPresentation.title} · ${selectedPresentation.slide_count} 页`
                    : '未选择'}
                </p>
              </div>
              <div className="rounded-lg border border-border bg-card p-3">
                <p className="text-[11px] text-muted-foreground">PPT 翻页方式</p>
                <p className="mt-0.5 text-[13px] font-medium">
                  {navigationMode === 'independent' ? '自由翻页' : '实时同步'}
                </p>
              </div>
              <p className="rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                创建后课堂立即进入进行中状态并生成邀请码，学生可凭邀请码或课程内入口加入。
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
              <Button
                size="sm"
                disabled={!canNext}
                onClick={() => setStep((value) => Math.min(4, value + 1))}
              >
                下一步
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            ) : (
              <Button size="sm" disabled={!canNext || submitting} onClick={() => void submit()}>
                <MonitorPlay className="h-3.5 w-3.5" />
                {submitting ? '创建中…' : '创建并进入课堂'}
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
