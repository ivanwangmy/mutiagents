import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from 'react'
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Maximize2,
  Minimize2,
  RefreshCw,
} from 'lucide-react'
import { navigate } from '../lib/router'
import { cn } from '../lib/utils'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import type { PresentationDetail, PresentationSlide } from '../types/presentation'
import type { CourseSummary } from '../types/user'
import { Badge } from '../components/ui/badge'
import { Button, buttonVariants } from '../components/ui/button'
import { Input } from '../components/ui/input'

const RENDER_STATUS_LABELS: Record<string, string> = {
  pending: '待渲染',
  rendering: '渲染中',
  ready: '已渲染',
  partial: '部分就绪',
  failed: '渲染失败',
}

const JOB_STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  running: '执行中',
  succeeded: '成功',
  failed: '失败',
  timeout: '超时',
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

function imageUrl(slide: PresentationSlide, version: string): string {
  const base = api.presentationSlideImageUrl(slide.image_url)
  return `${base}${base.includes('?') ? '&' : '?'}v=${encodeURIComponent(version)}`
}

function SlideThumbnail({
  slide,
  version,
}: {
  slide: PresentationSlide
  version: string
}) {
  const [failed, setFailed] = useState(false)
  if (slide.image_status !== 'ready' || failed) {
    return (
      <div className="flex h-20 w-full flex-col items-center justify-center rounded bg-muted px-2 text-center text-[10px] text-muted-foreground lg:h-24">
        <FileText className="mb-1 h-4 w-4" />
        {failed ? '图片异常 · 文本页' : '文本降级'}
      </div>
    )
  }
  return (
    <img
      className="h-20 w-full rounded bg-white object-contain lg:h-24"
      src={imageUrl(slide, version)}
      alt={`第 ${slide.slide_index} 页缩略图`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  )
}

function SlideTextFallback({
  slide,
  reason,
}: {
  slide: PresentationSlide
  reason: string
}) {
  return (
    <div className="w-full max-w-3xl rounded-lg border border-border bg-card p-6 text-foreground shadow-pop sm:p-10">
      <p className="mb-5 rounded-md bg-warning/10 px-3 py-2 text-xs text-warning">{reason}</p>
      <h2 className="text-xl font-semibold tracking-title sm:text-2xl">
        {slide.title || `第 ${slide.slide_index} 页`}
      </h2>
      <p className="mt-5 whitespace-pre-wrap text-sm leading-7 text-foreground/80">
        {slide.text_content || '本页没有可展示的解析文本。'}
      </p>
      {slide.notes ? (
        <div className="mt-6 border-t border-border pt-4 text-xs leading-6 text-muted-foreground">
          <p className="font-medium">演讲者备注</p>
          <p className="mt-1 whitespace-pre-wrap">{slide.notes}</p>
        </div>
      ) : null}
    </div>
  )
}

export function PresentationReaderPage({
  courseId,
  presentationId,
}: {
  courseId: string
  presentationId: string
}) {
  const user = useAuth((state) => state.user)
  const readerRef = useRef<HTMLDivElement | null>(null)
  const mountedRef = useRef(false)
  const loadRequestRef = useRef(0)
  const [detail, setDetail] = useState<PresentationDetail | null>(null)
  const [course, setCourse] = useState<CourseSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [rendering, setRendering] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [currentIndex, setCurrentIndex] = useState(0)
  const [pageInput, setPageInput] = useState<string | null>(null)
  const [failedImageKey, setFailedImageKey] = useState<string | null>(null)
  const [loadedImageKey, setLoadedImageKey] = useState<string | null>(null)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const [immersive, setImmersive] = useState(false)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      loadRequestRef.current += 1
    }
  }, [])

  const load = useCallback(async () => {
    if (!mountedRef.current) return
    const requestId = ++loadRequestRef.current
    try {
      const [presentation, courseDetail] = await Promise.all([
        api.getPresentation(presentationId),
        api.getCourse(courseId),
      ])
      if (mountedRef.current && requestId === loadRequestRef.current) {
        setDetail(presentation)
        setCourse(courseDetail)
      }
    } catch (err) {
      if (mountedRef.current && requestId === loadRequestRef.current) {
        setError(errorText(err, '课件加载失败'))
      }
    } finally {
      if (mountedRef.current && requestId === loadRequestRef.current) setLoading(false)
    }
  }, [courseId, presentationId])

  const reload = () => {
    setLoading(true)
    setError(null)
    setNotice(null)
    setDetail(null)
    setCourse(null)
    setPageInput(null)
    setFailedImageKey(null)
    setLoadedImageKey(null)
    void load()
  }

  useEffect(() => {
    const requestId = ++loadRequestRef.current
    Promise.all([api.getPresentation(presentationId), api.getCourse(courseId)])
      .then(([presentation, courseDetail]) => {
        if (mountedRef.current && requestId === loadRequestRef.current) {
          setDetail(presentation)
          setCourse(courseDetail)
        }
      })
      .catch((err: unknown) => {
        if (mountedRef.current && requestId === loadRequestRef.current) {
          setError(errorText(err, '课件加载失败'))
        }
      })
      .finally(() => {
        if (mountedRef.current && requestId === loadRequestRef.current) setLoading(false)
      })
  }, [courseId, presentationId])

  const slides = useMemo(
    () => [...(detail?.slides ?? [])].sort((a, b) => a.slide_index - b.slide_index),
    [detail?.slides],
  )
  const safeCurrentIndex = Math.max(0, Math.min(currentIndex, slides.length - 1))
  const goToPage = useCallback(
    (page: number) => {
      if (slides.length === 0) return
      setCurrentIndex(Math.max(0, Math.min(slides.length - 1, page)))
      setPageInput(null)
    },
    [slides.length],
  )

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target
      if (
        target instanceof HTMLElement &&
        (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
      ) {
        return
      }
      if (slides.length === 0) return
      if (event.key === 'ArrowLeft' || event.key === 'PageUp') {
        goToPage(safeCurrentIndex - 1)
      } else if (event.key === 'ArrowRight' || event.key === 'PageDown') {
        goToPage(safeCurrentIndex + 1)
      } else if (event.key === 'Home') {
        goToPage(0)
      } else if (event.key === 'End') {
        goToPage(slides.length - 1)
      } else {
        return
      }
      event.preventDefault()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [goToPage, safeCurrentIndex, slides.length])

  useEffect(() => {
    const onFullscreenChange = () => {
      const active = !!document.fullscreenElement
      setIsFullscreen(active)
      if (active) {
        setImmersive(false)
        setNotice(null)
      }
    }
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange)
  }, [])

  const currentSlide = slides[safeCurrentIndex]
  const currentImageKey = currentSlide && detail ? `${currentSlide.id}:${detail.updated_at}` : ''
  const imageFailed = !!currentImageKey && failedImageKey === currentImageKey
  const imageLoading =
    !!currentSlide &&
    currentSlide.image_status === 'ready' &&
    !imageFailed &&
    loadedImageKey !== currentImageKey
  const isOwner = !!user && !!course && course.teacher_id === user.id

  const jump = (event: FormEvent) => {
    event.preventDefault()
    const page = Number(pageInput ?? safeCurrentIndex + 1)
    if (!Number.isInteger(page)) {
      setPageInput(null)
      return
    }
    goToPage(page - 1)
  }

  const toggleFullscreen = async () => {
    if (immersive) {
      setImmersive(false)
      setIsFullscreen(false)
      setNotice(null)
      return
    }
    let timeoutId: number | undefined
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen()
      } else {
        if (!document.fullscreenEnabled || !readerRef.current) {
          throw new Error('当前环境不支持原生全屏')
        }
        await Promise.race([
          readerRef.current.requestFullscreen(),
          new Promise<never>((_, reject) => {
            timeoutId = window.setTimeout(() => reject(new Error('原生全屏请求超时')), 1500)
          }),
        ])
        if (!document.fullscreenElement) throw new Error('原生全屏未生效')
      }
    } catch {
      if (mountedRef.current) {
        setImmersive(true)
        setIsFullscreen(true)
        setError(null)
        setNotice('当前环境不支持原生全屏，已进入页面沉浸模式；浏览器工具栏仍可见。')
      }
    } finally {
      if (timeoutId !== undefined) window.clearTimeout(timeoutId)
    }
  }

  const render = async () => {
    if (!detail || rendering || !isOwner) return
    setRendering(true)
    setError(null)
    setNotice('正在同步渲染，请稍候…')
    try {
      const rendered = await api.renderPresentation(detail.id)
      if (!mountedRef.current) return
      setDetail(rendered)
      setPageInput(null)
      setFailedImageKey(null)
      setLoadedImageKey(null)
      if (rendered.render_status === 'failed') {
        setNotice(null)
        if (rendered.render_error || rendered.latest_render_job?.error_message) {
          console.warn('[presentation] render failed', {
            presentation: rendered.title,
            error: rendered.render_error ?? rendered.latest_render_job?.error_message,
          })
        }
        setError('课件处理失败，请重新上传或稍后重试。')
      } else {
        setNotice(
          rendered.render_status === 'partial'
            ? '渲染结束，部分页面仍未就绪，可查看明确标注的解析文本。'
            : `渲染完成，共 ${rendered.slide_count} 页。`,
        )
      }
    } catch (err) {
      if (mountedRef.current) {
        setNotice(null)
        setError(errorText(err, '课件渲染失败'))
      }
    } finally {
      if (mountedRef.current) setRendering(false)
    }
  }

  const displayError = error ?? (detail?.render_status === 'failed' ? '课件处理失败，请重新上传或稍后重试。' : null)

  return (
    <div
      ref={readerRef}
      className={cn(
        'flex h-dvh min-h-[480px] flex-col overflow-hidden bg-background text-foreground',
        immersive && 'fixed inset-0 z-50',
      )}
    >
      <header className="flex h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-2.5 sm:px-4">
        <div className="flex min-w-0 items-center gap-3">
          <Button
            variant="ghost"
            size="sm"
            className="shrink-0"
            onClick={() => navigate(`/courses/${courseId}`)}
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">返回课程</span>
          </Button>
          <div className="min-w-0 border-l border-border pl-3">
            <h1 className="truncate text-[13px] font-semibold leading-5 tracking-title">
              {detail?.title ?? '课件阅读器'}
            </h1>
            <p className="truncate text-[11px] leading-4 text-muted-foreground">
              {course?.name ?? '课程加载中'}
              {detail ? ` · v${detail.version} · ${detail.slide_count} 页` : ''}
            </p>
          </div>
          {detail ? (
            <Badge variant={detail.render_status === 'failed' ? 'danger' : 'outline'}>
              {RENDER_STATUS_LABELS[detail.render_status] ?? detail.render_status}
            </Badge>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {detail ? (
            <a
              className={buttonVariants({ variant: 'outline', size: 'sm' })}
              href={api.presentationDownloadUrl(detail.id)}
              download={detail.original_name}
            >
              <Download className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">下载原件</span>
            </a>
          ) : null}
          {detail && isOwner ? (
            <Button size="sm" disabled={rendering || loading} onClick={() => void render()}>
              <RefreshCw className="h-3.5 w-3.5" />
              {rendering
                ? '渲染中…'
                : detail.render_status === 'failed'
                  ? '重试渲染'
                  : detail.render_status === 'pending'
                    ? '开始渲染'
                    : '重新渲染'}
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            onClick={reload}
            disabled={loading || rendering}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            刷新
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            title={immersive ? '退出沉浸模式' : isFullscreen ? '退出全屏' : '全屏'}
            onClick={() => void toggleFullscreen()}
          >
            {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </Button>
        </div>
      </header>

      {displayError || notice ? (
        <div className="border-b border-border bg-card px-4 py-2 text-xs" aria-live="polite">
          {displayError ? <p className="text-danger">{displayError}</p> : null}
          {notice ? <p className="text-primary">{notice}</p> : null}
        </div>
      ) : null}

      {loading ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
          课件与课程信息加载中…
        </div>
      ) : !detail ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-4 text-sm text-muted-foreground">
          <p>{displayError ?? '课件不存在或不可访问'}</p>
          <Button variant="outline" onClick={reload}>
            重新加载
          </Button>
        </div>
      ) : detail.course_id !== courseId ? (
        <div className="flex flex-1 items-center justify-center text-sm text-danger">
          课件不属于当前课程
        </div>
      ) : slides.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
          本课件没有可展示的页面
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <aside className="shrink-0 border-b border-border bg-card p-2 lg:w-[208px] lg:border-b-0 lg:border-r">
            <div className="scrollbar-thin flex gap-2 overflow-x-auto lg:h-full lg:flex-col lg:overflow-x-hidden lg:overflow-y-auto">
              {slides.map((slide, index) => (
                <button
                  key={slide.id}
                  type="button"
                  className={cn(
                    'w-32 shrink-0 rounded-lg border p-1.5 text-left transition-colors lg:w-full',
                    index === safeCurrentIndex
                      ? 'border-primary/50 bg-primary-soft'
                      : 'border-border bg-card hover:border-input',
                  )}
                  onClick={() => goToPage(index)}
                  aria-label={`跳转到第 ${index + 1} 页`}
                  aria-current={index === safeCurrentIndex ? 'page' : undefined}
                >
                  <SlideThumbnail
                    key={`${slide.id}:${detail.updated_at}`}
                    slide={slide}
                    version={detail.updated_at}
                  />
                  <p className="mt-1.5 truncate text-[11px] text-muted-foreground">
                    {index + 1}. {slide.title || '未命名页面'}
                  </p>
                </button>
              ))}
            </div>
          </aside>

          <main className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex flex-wrap items-center justify-center gap-2 border-b border-border bg-card px-3 py-2">
              <Button
                variant="ghost"
                size="sm"
                disabled={safeCurrentIndex === 0}
                onClick={() => goToPage(safeCurrentIndex - 1)}
              >
                <ChevronLeft className="h-4 w-4" />
                上一页
              </Button>
              <form className="flex items-center gap-1.5" onSubmit={jump}>
                <Input
                  aria-label="页码"
                  type="number"
                  min={1}
                  max={slides.length}
                  className="h-8 w-16 px-2 text-center text-xs"
                  value={pageInput ?? safeCurrentIndex + 1}
                  onChange={(event) => setPageInput(event.target.value)}
                />
                <span className="text-xs text-muted-foreground">/ {slides.length}</span>
                <Button type="submit" variant="ghost" size="sm">
                  跳转
                </Button>
              </form>
              <Button
                variant="ghost"
                size="sm"
                disabled={safeCurrentIndex === slides.length - 1}
                onClick={() => goToPage(safeCurrentIndex + 1)}
              >
                下一页
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>

            <div className="relative flex min-h-0 flex-1 items-center justify-center overflow-auto bg-stage p-3 sm:p-6">
              {currentSlide.image_status === 'ready' && !imageFailed ? (
                <>
                  {imageLoading ? (
                    <p className="absolute text-xs text-muted-foreground">
                      第 {safeCurrentIndex + 1} 页 PNG 加载中…
                    </p>
                  ) : null}
                  <img
                    key={currentImageKey}
                    className={cn(
                      'max-h-full max-w-full rounded-sm bg-white object-contain shadow-pop ring-1 ring-black/5',
                      imageLoading && 'opacity-0',
                    )}
                    src={imageUrl(currentSlide, detail.updated_at)}
                    alt={`课件第 ${safeCurrentIndex + 1} 页：${currentSlide.title || '未命名页面'}`}
                    width={currentSlide.width ?? undefined}
                    height={currentSlide.height ?? undefined}
                    onLoad={() => setLoadedImageKey(currentImageKey)}
                    onError={() => setFailedImageKey(currentImageKey)}
                  />
                </>
              ) : (
                <div className="flex w-full flex-col items-center gap-3">
                  <SlideTextFallback
                    slide={currentSlide}
                    reason={
                      imageFailed
                        ? '本页 PNG 加载失败。以下仅为 PPTX 解析文本，不是课件渲染图。'
                        : `页面图片状态为 ${currentSlide.image_status}，尚未就绪。以下仅为 PPTX 解析文本，不是课件渲染图。`
                    }
                  />
                  {imageFailed ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setFailedImageKey(null)
                        setLoadedImageKey(null)
                      }}
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      重试加载本页图片
                    </Button>
                  ) : null}
                </div>
              )}
            </div>

            <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-card px-4 py-2 text-[11px] text-muted-foreground">
              <span>键盘 ← / →、PageUp / PageDown 翻页，Home / End 跳转首尾页</span>
              {detail.latest_render_job ? (
                <span>
                  最近渲染：{JOB_STATUS_LABELS[detail.latest_render_job.status] ??
                    detail.latest_render_job.status}{' '}
                  · 第 {detail.latest_render_job.attempt} 次
                  {detail.latest_render_job.error_code
                    ? ` · ${detail.latest_render_job.error_code}`
                    : ''}
                </span>
              ) : (
                <span>尚无渲染任务</span>
              )}
            </footer>
          </main>
        </div>
      )}
    </div>
  )
}
