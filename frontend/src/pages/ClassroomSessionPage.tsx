import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleExclamationPoint,
  Copy,
  Info,
  LayoutGrid,
  LogOut,
  Maximize2,
  MessagesSquare,
  Minimize2,
  Pencil,
  Users,
  X,
} from 'lucide-react'
import { AgentAvatar } from '../components/classroom/AgentAvatar'
import { DiscussionPanel } from '../components/classroom/DiscussionPanel'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogTitle } from '../components/ui/dialog'
import { Tabs } from '../components/ui/tabs'
import { cn } from '../lib/utils'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import { useClassroomStore } from '../store/classroom'
import {
  selectIsTeacher,
  useClassroomSessionStore,
  type SessionConnection,
} from '../store/classroomSession'
import type { PresentationDetail, PresentationSlide } from '../types/presentation'

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

function slideImageUrl(slide: PresentationSlide, version: string): string {
  const base = api.presentationSlideImageUrl(slide.image_url)
  return `${base}${base.includes('?') ? '&' : '?'}v=${encodeURIComponent(version)}`
}

const CONNECTION_LABEL: Record<SessionConnection, string> = {
  idle: '未连接',
  connecting: '连接中…',
  live: '已连接',
  reconnecting: '重连中…',
  closed: '已断开',
}

function SlideImage({
  slide,
  slideIndex,
  version,
}: {
  slide: PresentationSlide
  slideIndex: number
  version: string
}) {
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)

  if (slide.image_status !== 'ready' || failed) {
    return (
      <div className="my-auto w-full max-w-3xl rounded-lg border border-border bg-card p-6 text-foreground shadow-pop sm:p-10">
        <p className="mb-5 rounded-md bg-warning/10 px-3 py-2 text-xs text-warning">
          {failed ? '本页图片加载失败，以下为解析文本。' : `页面图片尚未就绪（${slide.image_status}），以下为解析文本。`}
        </p>
        <h2 className="text-xl font-semibold tracking-title">{slide.title || `第 ${slideIndex} 页`}</h2>
        <p className="mt-4 whitespace-pre-wrap text-sm leading-7 text-foreground/80">
          {slide.text_content || '本页没有可展示的解析文本。'}
        </p>
      </div>
    )
  }

  return (
    <>
      {!loaded ? <p className="absolute text-xs text-muted-foreground">第 {slideIndex} 页加载中…</p> : null}
      <img
        className={cn(
          'my-auto max-h-full max-w-full rounded-sm bg-white object-contain shadow-pop ring-1 ring-black/5',
          !loaded && 'opacity-0',
        )}
        src={slideImageUrl(slide, version)}
        alt={`课件第 ${slideIndex} 页：${slide.title || '未命名页面'}`}
        width={slide.width ?? undefined}
        height={slide.height ?? undefined}
        onLoad={() => setLoaded(true)}
        onError={() => setFailed(true)}
      />
    </>
  )
}

export function ClassroomSessionPage({ courseId, sessionId }: { courseId: string; sessionId: string }) {
  const user = useAuth((state) => state.user)

  const bootstrap = useClassroomStore((state) => state.bootstrap)
  const openConversation = useClassroomStore((state) => state.openConversation)
  const agents = useClassroomStore((state) => state.agents)
  const citationNotice = useClassroomStore((state) => state.citationNotice)
  const clearCitationNotice = useClassroomStore((state) => state.clearCitationNotice)
  const slideContext = useClassroomStore((state) => state.slideContext)

  const connect = useClassroomSessionStore((state) => state.connect)
  const disconnect = useClassroomSessionStore((state) => state.disconnect)
  const changeSlide = useClassroomSessionStore((state) => state.changeSlide)
  const changeReadingPage = useClassroomSessionStore((state) => state.changeReadingPage)
  const changeNavigationMode = useClassroomSessionStore((state) => state.changeNavigationMode)
  const session = useClassroomSessionStore((state) => state.session)
  const currentSlideIndex = useClassroomSessionStore((state) => state.currentSlideIndex)
  const navigationMode = useClassroomSessionStore((state) => state.navigationMode)
  const participants = useClassroomSessionStore((state) => state.participants)
  const status = useClassroomSessionStore((state) => state.status)
  const connection = useClassroomSessionStore((state) => state.connection)
  const loading = useClassroomSessionStore((state) => state.loading)
  const sessionError = useClassroomSessionStore((state) => state.error)
  const clearSessionError = useClassroomSessionStore((state) => state.clearError)
  const isTeacher = useClassroomSessionStore((state) => selectIsTeacher(state, user?.id))

  const [detail, setDetail] = useState<PresentationDetail | null>(null)
  const [presLoading, setPresLoading] = useState(true)
  const [presError, setPresError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [panelOpen, setPanelOpen] = useState(true)
  const [panelTab, setPanelTab] = useState<'chat' | 'info'>('chat')
  const [mobilePanel, setMobilePanel] = useState(false)
  const [thumbsOpen, setThumbsOpen] = useState(false)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [comboIds, setComboIds] = useState<string[]>([])
  const [comboOpen, setComboOpen] = useState(false)
  const [comboDraft, setComboDraft] = useState<string[]>([])
  const [comboSaving, setComboSaving] = useState(false)
  const [comboError, setComboError] = useState<string | null>(null)
  const [modeSaving, setModeSaving] = useState(false)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const openedConversationRef = useRef<string | null>(null)
  const comboRef = useRef<string | null>(null)

  useEffect(() => {
    void connect(sessionId, user?.id ?? null)
    return () => disconnect()
  }, [connect, disconnect, sessionId, user?.id])

  useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  useEffect(() => {
    const convId = session?.conversation_id
    if (convId && convId !== openedConversationRef.current) {
      openedConversationRef.current = convId
      void openConversation(convId)
    }
  }, [session?.conversation_id, openConversation])

  useEffect(() => {
    const presentationId = session?.presentation_id
    if (!presentationId) return
    let cancelled = false
    api
      .getPresentation(presentationId)
      .then((pres) => {
        if (!cancelled) setDetail(pres)
      })
      .catch((err: unknown) => {
        if (!cancelled) setPresError(errorText(err, '课件加载失败'))
      })
      .finally(() => {
        if (!cancelled) setPresLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [session?.presentation_id])

  useEffect(() => {
    return () => clearCitationNotice()
  }, [clearCitationNotice])

  useEffect(() => {
    const onFullscreenChange = () => setIsFullscreen(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange)
  }, [])

  const comboKey = session?.agent_ids.join(',') ?? ''

  useEffect(() => {
    setComboIds(comboKey ? comboKey.split(',') : [])
  }, [comboKey])

  // 教师调整课堂 Agent 组合后，学生端通过 SSE 收到 session 更新并重载讨论参与者。
  useEffect(() => {
    const convId = session?.conversation_id
    if (!convId) return
    if (comboRef.current === null) {
      comboRef.current = comboKey
      return
    }
    if (comboRef.current === comboKey) return
    comboRef.current = comboKey
    void openConversation(convId)
  }, [comboKey, session?.conversation_id, openConversation])

  const teacherEditable = isTeacher && status === 'active'

  const openComboDialog = () => {
    setComboDraft(comboIds)
    setComboError(null)
    setComboOpen(true)
  }

  const toggleComboAgent = (agentId: string) => {
    setComboError(null)
    setComboDraft((current) => {
      if (current.includes(agentId)) {
        if (current.length === 1) {
          setComboError('课堂至少需要保留 1 个 Agent')
          return current
        }
        return current.filter((item) => item !== agentId)
      }
      if (current.length >= 3) {
        setComboError('当前后端最多支持 3 位课堂 Agent')
        return current
      }
      return [...current, agentId]
    })
  }

  const saveCombo = async () => {
    if (!session || comboDraft.length === 0 || comboSaving) return
    setComboSaving(true)
    setComboError(null)
    try {
      const updated = await api.updateSessionAgents(session.id, comboDraft)
      setComboIds(updated.agent_ids)
      comboRef.current = updated.agent_ids.join(',')
      setComboOpen(false)
      if (updated.conversation_id) await openConversation(updated.conversation_id)
    } catch (err) {
      setComboError(errorText(err, '课堂 Agent 组合保存失败'))
    } finally {
      setComboSaving(false)
    }
  }

  const slides = useMemo(
    () => [...(detail?.slides ?? [])].sort((a, b) => a.slide_index - b.slide_index),
    [detail?.slides],
  )
  const safeIndex = Math.max(0, Math.min(currentSlideIndex - 1, slides.length - 1))
  const currentSlide = slides[safeIndex]
  const ended = !!status && status !== 'active'
  const slideCount = detail?.slide_count ?? slides.length
  const studentFree = !isTeacher && navigationMode === 'independent'
  const canPage = !ended && (isTeacher || studentFree)

  const goPrev = () => {
    if (!canPage || currentSlideIndex <= 1) return
    if (isTeacher) void changeSlide(currentSlideIndex - 1)
    else void changeReadingPage(currentSlideIndex - 1)
  }
  const goNext = () => {
    if (!canPage || currentSlideIndex >= slideCount) return
    if (isTeacher) void changeSlide(currentSlideIndex + 1)
    else void changeReadingPage(currentSlideIndex + 1)
  }
  const jumpTo = (index: number) => {
    if (!canPage) return
    if (isTeacher) void changeSlide(index + 1)
    else void changeReadingPage(index + 1)
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (target?.closest('input, textarea, [contenteditable="true"]')) return
      if (!canPage) return
      if (event.key === 'ArrowLeft' && currentSlideIndex > 1) {
        if (isTeacher) void changeSlide(currentSlideIndex - 1)
        else void changeReadingPage(currentSlideIndex - 1)
      }
      if (event.key === 'ArrowRight' && currentSlideIndex < slideCount) {
        if (isTeacher) void changeSlide(currentSlideIndex + 1)
        else void changeReadingPage(currentSlideIndex + 1)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [
    canPage,
    changeReadingPage,
    changeSlide,
    currentSlideIndex,
    isTeacher,
    slideCount,
  ])

  const switchMode = async (mode: 'synchronized' | 'independent') => {
    if (!session || mode === navigationMode || modeSaving) return
    if (
      mode === 'synchronized' &&
      !window.confirm('切回实时同步后，所有学生将跳转到您当前的页码。确定切换？')
    ) {
      return
    }
    setModeSaving(true)
    setActionError(null)
    try {
      await changeNavigationMode(mode)
    } finally {
      setModeSaving(false)
    }
  }

  const copyCode = async () => {
    if (!session?.invite_code) return
    try {
      await navigator.clipboard.writeText(session.invite_code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  const toggleFullscreen = async () => {
    if (document.fullscreenElement) {
      await document.exitFullscreen().catch(() => undefined)
      return
    }
    try {
      await stageRef.current?.requestFullscreen()
    } catch {
      /* 浏览器不允许时保持普通视图 */
    }
  }

  const leave = async () => {
    if (!session || busy) return
    if (!window.confirm('确定离开课堂？离开后可凭邀请码重新加入，历史讨论会保留。')) return
    setBusy(true)
    setActionError(null)
    try {
      await api.leaveSession(session.id)
      navigate(`/courses/${courseId}`)
    } catch (err) {
      setActionError(errorText(err, '离开课堂失败'))
    } finally {
      setBusy(false)
    }
  }

  const endSession = async () => {
    if (!session || busy) return
    if (!window.confirm('确定结束本次实时课堂？结束后学生端将同步停止。')) return
    setBusy(true)
    setActionError(null)
    try {
      await api.endSession(session.id)
      navigate(`/courses/${courseId}`)
    } catch (err) {
      setActionError(errorText(err, '结束课堂失败'))
    } finally {
      setBusy(false)
    }
  }

  const archiveSession = async () => {
    if (!session || busy) return
    if (!window.confirm('确定归档该课堂？归档后不再显示在默认列表，但仍可回看。')) return
    setBusy(true)
    setActionError(null)
    try {
      await api.archiveSession(session.id)
      navigate(`/courses/${courseId}`)
    } catch (err) {
      setActionError(errorText(err, '归档课堂失败'))
    } finally {
      setBusy(false)
    }
  }

  const deleteSession = async () => {
    if (!session || busy) return
    if (!window.confirm('确定删除该课堂？此操作不可在界面恢复；历史讨论与学情证据仍保留在系统中。')) return
    setBusy(true)
    setActionError(null)
    try {
      await api.deleteSession(session.id)
      navigate(`/courses/${courseId}`)
    } catch (err) {
      setActionError(errorText(err, '删除课堂失败'))
    } finally {
      setBusy(false)
    }
  }

  const showError = actionError ?? sessionError ?? presError

  const panelBody = (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-border px-3">
        <Tabs
          variant="pill"
          className="border-0 bg-transparent p-0"
          items={[
            { value: 'chat', label: '课堂对话', icon: <MessagesSquare className="h-3.5 w-3.5" /> },
            { value: 'info', label: '课堂信息', icon: <Info className="h-3.5 w-3.5" /> },
          ]}
          value={panelTab}
          onChange={setPanelTab}
        />
        {slideContext ? (
          <span
            className="ml-auto truncate text-[10px] text-muted-foreground"
            title={`本轮 Agent 已注入课件第 ${slideContext.currentSlideIndex} 页（${
              slideContext.contextScope === 'student' ? '个人阅读页' : '课堂共享页'
            }）`}
          >
            本轮参考：第 {slideContext.currentSlideIndex} 页
          </span>
        ) : null}
        <Button
          variant="ghost"
          size="icon-xs"
          className={slideContext ? '' : 'ml-auto'}
          title="收起面板"
          onClick={() => setPanelOpen(false)}
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
      {panelTab === 'chat' ? (
        <DiscussionPanel
          onNewConversation={() => undefined}
          heading="课堂对话"
          readOnly={ended}
          readOnlyHint="本次课堂已结束，多智能体讨论记录为只读。"
        />
      ) : (
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 scrollbar-thin">
          <section>
            <h3 className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              课堂
            </h3>
            <dl className="mt-2 space-y-2">
              <div className="flex items-center justify-between gap-3 text-xs">
                <dt className="text-muted-foreground">课堂名称</dt>
                <dd className="truncate font-medium">{session?.title ?? '—'}</dd>
              </div>
              <div className="flex items-center justify-between gap-3 text-xs">
                <dt className="text-muted-foreground">课件</dt>
                <dd className="truncate font-medium">{session?.presentation_title ?? '—'}</dd>
              </div>
              <div className="flex items-center justify-between gap-3 text-xs">
                <dt className="text-muted-foreground">翻页方式</dt>
                <dd className="font-medium">
                  {navigationMode === 'independent' ? '自由翻页' : '实时同步'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3 text-xs">
                <dt className="text-muted-foreground">
                  {isTeacher ? '课堂共享页' : studentFree ? '我的阅读页' : '跟随页码'}
                </dt>
                <dd className="tabular-nums font-medium">
                  第 {isTeacher || studentFree ? currentSlideIndex : session?.current_slide_index ?? currentSlideIndex} / {slideCount || '—'} 页
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3 text-xs">
                <dt className="text-muted-foreground">连接状态</dt>
                <dd className="font-medium">{CONNECTION_LABEL[connection]}</dd>
              </div>
              {isTeacher && session?.invite_code ? (
                <div className="flex items-center justify-between gap-3 text-xs">
                  <dt className="text-muted-foreground">邀请码</dt>
                  <dd>
                    <button
                      type="button"
                      onClick={() => void copyCode()}
                      className="inline-flex items-center gap-1.5 rounded-md bg-primary-soft px-2 py-1 font-mono text-[11px] tracking-[0.12em] text-primary"
                    >
                      {session.invite_code}
                      <Copy className="h-3 w-3" />
                      {copied ? '已复制' : ''}
                    </button>
                  </dd>
                </div>
              ) : null}
            </dl>
          </section>

          {isTeacher && !ended ? (
            <section>
              <h3 className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                PPT 翻页方式
              </h3>
              <div className="mt-2 grid gap-2">
                {[
                  {
                    value: 'synchronized' as const,
                    label: '实时同步',
                    hint: '教师控制翻页，学生自动跟随',
                  },
                  {
                    value: 'independent' as const,
                    label: '自由翻页',
                    hint: '学生独立浏览，不受教师翻页影响',
                  },
                ].map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    disabled={modeSaving}
                    onClick={() => void switchMode(option.value)}
                    className={cn(
                      'rounded-md border px-3 py-2 text-left transition-colors',
                      navigationMode === option.value
                        ? 'border-primary/50 bg-primary-soft'
                        : 'border-border bg-card hover:border-input',
                      modeSaving ? 'opacity-60' : '',
                    )}
                  >
                    <span className="flex items-center justify-between text-xs font-medium">
                      {option.label}
                      {navigationMode === option.value ? (
                        <span className="text-[10px] text-primary">当前</span>
                      ) : null}
                    </span>
                    <span className="mt-0.5 block text-[10px] text-muted-foreground">
                      {option.hint}
                    </span>
                  </button>
                ))}
              </div>
            </section>
          ) : null}

          <section>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                课堂 Agent 组合 · {comboIds.length}
              </h3>
              {teacherEditable ? (
                <button
                  type="button"
                  onClick={openComboDialog}
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-primary transition-colors hover:bg-primary-soft"
                >
                  <Pencil className="h-3 w-3" />
                  调整组合
                </button>
              ) : (
                <span className="text-[10px] text-muted-foreground">教师配置 · 学生只读</span>
              )}
            </div>
            <ul className="mt-2 space-y-1.5">
              {comboIds.length === 0 ? (
                <li className="rounded-md bg-muted/50 px-3 py-4 text-center text-[11px] text-muted-foreground">
                  正在读取课堂 Agent 组合…
                </li>
              ) : (
                comboIds.map((agentId) => {
                  const agent = agents.find((item) => item.id === agentId)
                  if (!agent) return null
                  return (
                    <li
                      key={agent.id}
                      className="flex items-start gap-2.5 rounded-md px-2 py-1.5 hover:bg-muted/50"
                    >
                      <AgentAvatar agent={agent} size="sm" />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-xs font-medium">{agent.name}</span>
                          <span className="shrink-0 rounded-full border border-border bg-card px-1.5 py-0.5 text-[10px] text-muted-foreground">
                            {agent.role_label}
                          </span>
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[10px] leading-4 text-muted-foreground">
                          {agent.short_description}
                        </p>
                      </div>
                    </li>
                  )
                })
              )}
            </ul>
          </section>

          <section>
            <h3 className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              参与者 · {participants.length}
            </h3>
            <ul className="mt-2 space-y-1.5">
              {participants.length === 0 ? (
                <li className="rounded-md bg-muted/50 px-3 py-4 text-center text-[11px] text-muted-foreground">
                  还没有其他成员加入
                </li>
              ) : (
                participants.map((participant) => (
                  <li
                    key={participant.user_id}
                    className="flex items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-muted/50"
                  >
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-muted text-[10px] font-semibold text-muted-foreground">
                      {participant.name.slice(0, 1)}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-xs font-medium">{participant.name}</span>
                      <span className="block text-[10px] text-muted-foreground">
                        {participant.role === 'teacher' ? '教师' : '学生'}
                        {participant.joined_at
                          ? ` · ${new Date(participant.joined_at).toLocaleTimeString('zh-CN', {
                              hour: '2-digit',
                              minute: '2-digit',
                            })} 加入`
                          : ''}
                      </span>
                    </span>
                  </li>
                ))
              )}
            </ul>
          </section>

          <div className="border-t border-border pt-3 space-y-2">
            {isTeacher ? (
              <>
                <Button
                  variant="outline"
                  className="w-full justify-center text-danger hover:bg-danger/10"
                  disabled={busy || ended}
                  onClick={() => void endSession()}
                >
                  <LogOut className="h-3.5 w-3.5" />
                  结束课堂
                </Button>
                {ended && status !== 'archived' && (
                  <Button
                    variant="outline"
                    className="w-full justify-center"
                    disabled={busy}
                    onClick={() => void archiveSession()}
                  >
                    归档课堂
                  </Button>
                )}
                {ended && (
                  <Button
                    variant="outline"
                    className="w-full justify-center text-danger hover:bg-danger/10"
                    disabled={busy}
                    onClick={() => void deleteSession()}
                  >
                    删除课堂
                  </Button>
                )}
              </>
            ) : (
              <Button
                variant="outline"
                className="w-full justify-center"
                disabled={busy}
                onClick={() => void leave()}
              >
                <LogOut className="h-3.5 w-3.5" />
                离开课堂
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  )

  return (
    <div className="flex h-dvh min-h-[520px] flex-col overflow-hidden bg-background text-foreground">
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border bg-card px-2.5 sm:px-4">
        <Button
          variant="ghost"
          size="icon-sm"
          className="shrink-0"
          title="返回课程"
          onClick={() => navigate(`/courses/${courseId}`)}
        >
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <div className="min-w-0 border-l border-border pl-2.5">
          <h1 className="truncate text-[13px] font-semibold leading-5 tracking-title">
            {session?.title ?? '实时课堂'}
          </h1>
          <p className="truncate text-[11px] leading-4 text-muted-foreground">
            {session?.presentation_title ?? '课件加载中'}
            {slideCount ? ` · 共 ${slideCount} 页` : ''}
            {isTeacher
              ? ` · ${navigationMode === 'independent' ? '学生可自由翻页' : '实时同步已开启'}`
              : ` · ${navigationMode === 'independent' ? '自由阅读模式' : '正在跟随教师'}`}
          </p>
        </div>

        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          <Badge
            variant={connection === 'live' ? 'success' : 'outline'}
            className="hidden sm:inline-flex"
          >
            <span
              className={cn(
                'mr-1 inline-block h-1.5 w-1.5 rounded-full',
                connection === 'live'
                  ? 'bg-success'
                  : connection === 'reconnecting' || connection === 'connecting'
                    ? 'animate-pulse bg-warning'
                    : 'bg-muted-foreground/40',
              )}
            />
            {CONNECTION_LABEL[connection]}
          </Badge>
          <Badge variant="outline" className="hidden md:inline-flex">
            <Users className="mr-1 h-3 w-3" />
            {participants.length} 人
          </Badge>
          {isTeacher && session?.invite_code ? (
            <Button
              variant="outline"
              size="sm"
              className="hidden font-mono text-[11px] tracking-[0.14em] lg:inline-flex"
              onClick={() => void copyCode()}
              title="复制课堂邀请码"
            >
              <Copy className="h-3 w-3" />
              {session.invite_code}
              {copied ? <span className="text-success">已复制</span> : null}
            </Button>
          ) : null}
          {ended ? (
            <Badge variant="danger">课堂已结束</Badge>
          ) : isTeacher ? (
            <Button
              variant="outline"
              size="sm"
              className="text-danger hover:bg-danger/10"
              disabled={busy}
              onClick={() => void endSession()}
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">结束课堂</span>
            </Button>
          ) : (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => void leave()}>
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">离开课堂</span>
            </Button>
          )}
          <Button
            variant="ghost"
            size="icon-sm"
            className="lg:hidden"
            title="课堂对话"
            onClick={() => setMobilePanel(true)}
          >
            <MessagesSquare className="h-4 w-4" />
          </Button>
        </div>
      </header>

      {showError ? (
        <div className="flex items-center gap-2 border-b border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">
          <CircleExclamationPoint className="h-3.5 w-3.5 shrink-0" />
          <span className="flex-1">{showError}</span>
          <button
            type="button"
            onClick={() => {
              setActionError(null)
              clearSessionError()
              setPresError(null)
            }}
            className="rounded p-0.5 hover:bg-danger/10"
            aria-label="关闭错误提示"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      {citationNotice ? (
        <div className="flex items-center gap-2 border-b border-warning/20 bg-warning/10 px-4 py-2 text-xs text-warning">
          <CircleExclamationPoint className="h-3.5 w-3.5 shrink-0" />
          <span className="flex-1">
            引用校验未通过：
            {citationNotice.agent_id ? `${citationNotice.agent_id} 的` : ''}发言引用了
            {citationNotice.invalid.length > 0
              ? ` 快照外页码 [${citationNotice.invalid.join(', ')}]`
              : ' 非法页码'}
            ，该条消息未发布。可用页码范围仅限当前页与检索结果。
          </span>
          <button
            type="button"
            onClick={clearCitationNotice}
            className="rounded p-0.5 hover:bg-warning/10"
            aria-label="关闭提示"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      {loading && !session ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
          课堂信息加载中…
        </div>
      ) : !session ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3">
          <p className="text-sm text-muted-foreground">{sessionError ?? '课堂不存在或已结束'}</p>
          <Button variant="outline" onClick={() => navigate(`/courses/${courseId}`)}>
            返回课程
          </Button>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1">
          <div className="flex min-w-0 flex-1 flex-col">
            <div ref={stageRef} className="relative flex min-h-0 flex-1 flex-col bg-stage">
              {presLoading ? (
                <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
                  课件加载中…
                </div>
              ) : !detail || slides.length === 0 ? (
                <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
                  课件没有可展示的页面
                </div>
              ) : (
                <>
                  <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto px-4 pb-20 pt-5 sm:px-8">
                    {currentSlide ? (
                      <SlideImage
                        key={currentSlide.id}
                        slide={currentSlide}
                        slideIndex={currentSlideIndex}
                        version={detail.updated_at}
                      />
                    ) : null}
                  </div>

                  <div className="pointer-events-none absolute inset-x-0 bottom-4 flex justify-center px-4">
                    <div className="pointer-events-auto flex items-center gap-0.5 rounded-full border border-border bg-card/95 p-1 shadow-float backdrop-blur">
                      {isTeacher || studentFree ? (
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          title="上一页"
                          disabled={ended || currentSlideIndex <= 1}
                          onClick={goPrev}
                        >
                          <ChevronLeft className="h-4 w-4" />
                        </Button>
                      ) : null}
                      <span className="min-w-[74px] px-1 text-center text-xs tabular-nums text-foreground/80">
                        {isTeacher
                          ? `${currentSlideIndex} / ${slideCount}`
                          : studentFree
                            ? `${currentSlideIndex} / ${slideCount} · 自由`
                            : `跟随 · ${currentSlideIndex}/${slideCount}`}
                      </span>
                      {isTeacher || studentFree ? (
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          title="下一页"
                          disabled={ended || currentSlideIndex >= slideCount}
                          onClick={goNext}
                        >
                          <ChevronRight className="h-4 w-4" />
                        </Button>
                      ) : null}
                      <span className="mx-1 h-4 w-px bg-border" />
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        title="页面缩略图"
                        className={cn(thumbsOpen && 'bg-muted text-foreground')}
                        onClick={() => setThumbsOpen((value) => !value)}
                      >
                        <LayoutGrid className="h-4 w-4" />
                      </Button>
                      <Button variant="ghost" size="icon-sm" title="全屏" onClick={() => void toggleFullscreen()}>
                        {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
                      </Button>
                    </div>
                  </div>

                  {ended ? (
                    <div className="absolute inset-0 z-20 flex items-center justify-center bg-background/70 backdrop-blur-sm">
                      <div className="mx-4 rounded-xl border border-border bg-card p-6 text-center shadow-pop">
                        <p className="text-base font-semibold">本次课堂已结束</p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          讨论记录保留在课程中，可随时回看。
                        </p>
                        <Button className="mt-4" onClick={() => navigate(`/courses/${courseId}`)}>
                          返回课程
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>

            {thumbsOpen && slides.length > 0 ? (
              <div className="no-scrollbar flex h-[104px] shrink-0 items-center gap-2 overflow-x-auto border-t border-border bg-card px-3 py-2">
                {slides.map((slide, index) => (
                  <button
                    key={slide.id}
                    type="button"
                    disabled={!canPage}
                    onClick={() => jumpTo(index)}
                    aria-label={`第 ${index + 1} 页`}
                    aria-current={index === safeIndex ? 'page' : undefined}
                    className={cn(
                      'w-[118px] shrink-0 rounded-md border p-1 text-left transition-colors',
                      index === safeIndex
                        ? 'border-primary/50 bg-primary-soft'
                        : 'border-border bg-card hover:border-input',
                      !canPage ? 'cursor-default' : 'cursor-pointer',
                    )}
                  >
                    <img
                      className="h-[58px] w-full rounded-sm bg-white object-contain"
                      src={slideImageUrl(slide, detail?.updated_at ?? '')}
                      alt={`第 ${index + 1} 页缩略图`}
                      loading="lazy"
                    />
                    <p className="mt-1 truncate text-[10px] text-muted-foreground">
                      {index + 1}. {slide.title || '未命名'}
                    </p>
                  </button>
                ))}
              </div>
            ) : null}
          </div>

          {panelOpen ? (
            <aside className="hidden w-[380px] shrink-0 flex-col border-l border-border bg-card lg:flex xl:w-[420px]">
              {panelBody}
            </aside>
          ) : (
            <aside className="hidden w-11 shrink-0 flex-col items-center border-l border-border bg-card py-3 lg:flex">
              <Button
                variant="ghost"
                size="icon-sm"
                title="展开课堂对话"
                onClick={() => setPanelOpen(true)}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
            </aside>
          )}
        </div>
      )}

      <Dialog open={mobilePanel} onOpenChange={setMobilePanel}>
        <DialogContent className="right-0 top-0 h-full w-[92vw] max-w-[400px] rounded-none border-y-0 border-r-0 p-0">
          <DialogTitle className="sr-only">课堂对话</DialogTitle>
          <div className="flex h-full flex-col">
            <div className="flex h-11 shrink-0 items-center justify-between border-b border-border px-3">
              <span className="text-xs font-semibold">课堂对话</span>
              <Button variant="ghost" size="icon-xs" onClick={() => setMobilePanel(false)}>
                <X className="h-4 w-4" />
              </Button>
            </div>
            <div className="flex min-h-0 flex-1 flex-col">
              <DiscussionPanel
                onNewConversation={() => undefined}
                heading="课堂对话"
                readOnly={ended}
                readOnlyHint="本次课堂已结束，多智能体讨论记录为只读。"
              />
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={comboOpen} onOpenChange={setComboOpen}>
        <DialogContent className="left-1/2 top-1/2 flex max-h-[84vh] w-[calc(100vw-2rem)] max-w-[520px] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl p-0 shadow-pop">
          <div className="shrink-0 border-b border-border px-5 py-4">
            <DialogTitle>调整课堂 Agent 组合</DialogTitle>
            <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
              组合与本节课堂绑定并立即对学生生效；讨论进行中无法调整。
            </p>
          </div>
          <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-5 py-4 scrollbar-thin">
            {agents.map((agent) => {
              const selected = comboDraft.includes(agent.id)
              return (
                <button
                  key={agent.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleComboAgent(agent.id)}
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
                    <p className="mt-0.5 line-clamp-2 text-[11px] leading-5 text-muted-foreground">
                      {agent.short_description}
                    </p>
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
            {comboError ? (
              <p className="text-[11px] leading-5 text-danger">{comboError}</p>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center justify-between gap-2 border-t border-border px-5 py-3">
            <span className="text-[11px] text-muted-foreground">
              已选择 {comboDraft.length}/3
            </span>
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="sm" disabled={comboSaving} onClick={() => setComboOpen(false)}>
                取消
              </Button>
              <Button
                size="sm"
                disabled={comboSaving || comboDraft.length === 0}
                onClick={() => void saveCombo()}
              >
                {comboSaving ? '保存中…' : '保存组合'}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
