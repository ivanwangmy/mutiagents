import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Download, Eye, FileUp, MonitorPlay, RefreshCw, Replace, Trash2 } from 'lucide-react'
import { navigate } from '../../lib/router'
import { api } from '../../services/api'
import type { PresentationDetail, PresentationSummary } from '../../types/presentation'
import { Badge } from '../ui/badge'
import { Button, buttonVariants } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import { Field, Input } from '../ui/input'

const COMPATIBILITY_NOTICE = '部分 PPT 特殊效果可能无法完整呈现，建议在阅读器中检查。'

/** 普通用户只看到业务状态，兼容性诊断细节保留在后端与日志中。 */
function presentationStatus(presentation: PresentationSummary): {
  label: string
  variant: 'success' | 'warning' | 'danger' | 'neutral'
} {
  if (presentation.render_status === 'failed') return { label: '处理失败', variant: 'danger' }
  if (presentation.render_status === 'rendering') return { label: '处理中', variant: 'warning' }
  if (presentation.render_status === 'partial') return { label: '部分就绪', variant: 'warning' }
  if (presentation.render_status === 'ready') return { label: '已就绪', variant: 'success' }
  if (presentation.status === 'ready') return { label: '可用', variant: 'success' }
  return { label: '暂无处理状态', variant: 'neutral' }
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

export function CoursePresentationsPanel({
  courseId,
  isOwner,
}: {
  courseId: string
  isOwner: boolean
}) {
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const replaceInputRef = useRef<HTMLInputElement | null>(null)
  const replaceTargetRef = useRef<PresentationSummary | null>(null)
  const uploadAbortRef = useRef<AbortController | null>(null)
  const mountedRef = useRef(false)
  const loadRequestRef = useRef(0)
  const [presentations, setPresentations] = useState<PresentationSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      loadRequestRef.current += 1
      uploadAbortRef.current?.abort()
    }
  }, [])

  const loadPresentations = useCallback(async () => {
    if (!mountedRef.current) return
    const requestId = ++loadRequestRef.current
    try {
      const list = await api.listPresentations(courseId)
      if (mountedRef.current && requestId === loadRequestRef.current) {
        setPresentations(list)
      }
    } catch (err) {
      if (mountedRef.current && requestId === loadRequestRef.current) {
        setError(errorText(err, '课件列表加载失败'))
      }
    } finally {
      if (mountedRef.current && requestId === loadRequestRef.current) setLoading(false)
    }
  }, [courseId])

  useEffect(() => {
    const requestId = ++loadRequestRef.current
    api
      .listPresentations(courseId)
      .then((list) => {
        if (mountedRef.current && requestId === loadRequestRef.current) {
          setPresentations(list)
        }
      })
      .catch((err: unknown) => {
        if (mountedRef.current && requestId === loadRequestRef.current) {
          setError(errorText(err, '课件列表加载失败'))
        }
      })
      .finally(() => {
        if (mountedRef.current && requestId === loadRequestRef.current) setLoading(false)
      })
  }, [courseId])

  const showRenderResult = (detail: PresentationDetail, title: string) => {
    if (detail.render_status === 'failed') {
      if (detail.render_error || detail.latest_render_job?.error_message) {
        console.warn('[presentation] render failed', {
          presentation: title,
          error: detail.render_error ?? detail.latest_render_job?.error_message,
        })
      }
      setNotice(`《${title}》已完成解析，但渲染失败`)
      setError('课件处理失败，请重新上传或稍后重试。')
    } else if (detail.render_status === 'partial') {
      setError(null)
      setNotice(`《${title}》解析完成，部分页面已渲染`)
    } else {
      setError(null)
      setNotice(`《${title}》解析完成，渲染完成（${detail.slide_count} 页）`)
    }
  }

  const renderNewPresentation = async (summary: PresentationSummary) => {
    if (!mountedRef.current) return
    setBusy(`render:${summary.id}`)
    setUploadProgress(null)
    setNotice(`《${summary.title}》解析完成、正在渲染`)
    const detail = await api.renderPresentation(summary.id)
    if (mountedRef.current) showRenderResult(detail, summary.title)
  }

  const upload = async (event: FormEvent) => {
    event.preventDefault()
    if (!file || busy) return
    const controller = new AbortController()
    uploadAbortRef.current = controller
    setBusy('upload')
    setUploadProgress(null)
    setError(null)
    setNotice(null)
    let uploaded = false
    try {
      const summary = await api.uploadPresentation(
        courseId,
        { file, title },
        (percent) => {
          if (mountedRef.current) setUploadProgress(percent)
        },
        controller.signal,
      )
      uploaded = true
      if (!mountedRef.current) return
      setFile(null)
      setTitle('')
      if (fileInputRef.current) fileInputRef.current.value = ''
      await renderNewPresentation(summary)
    } catch (err) {
      if (!controller.signal.aborted && mountedRef.current) {
        setError(errorText(err, uploaded ? '课件已上传，但渲染失败' : '课件上传失败'))
        if (uploaded) setNotice('课件已上传并完成解析，但渲染未完成')
      }
    } finally {
      if (uploadAbortRef.current === controller) uploadAbortRef.current = null
      if (uploaded) await loadPresentations()
      if (mountedRef.current) {
        setBusy(null)
        setUploadProgress(null)
      }
    }
  }

  const replace = async (target: PresentationSummary, replacement: File) => {
    if (busy) return
    const controller = new AbortController()
    uploadAbortRef.current = controller
    setBusy(`replace:${target.id}`)
    setUploadProgress(null)
    setError(null)
    setNotice(null)
    let replaced = false
    try {
      const summary = await api.replacePresentation(
        target.id,
        { file: replacement, title: target.title },
        (percent) => {
          if (mountedRef.current) setUploadProgress(percent)
        },
        controller.signal,
      )
      replaced = true
      await renderNewPresentation(summary)
    } catch (err) {
      if (!controller.signal.aborted && mountedRef.current) {
        setError(errorText(err, replaced ? '新版本已上传，但渲染失败' : '课件替换失败'))
        if (replaced) setNotice('新版本已上传并完成解析，但渲染未完成')
      }
    } finally {
      if (uploadAbortRef.current === controller) uploadAbortRef.current = null
      if (replaced) await loadPresentations()
      if (mountedRef.current) {
        setBusy(null)
        setUploadProgress(null)
      }
    }
  }

  const startSession = async (presentation: PresentationSummary) => {
    if (busy) return
    setBusy(`session:${presentation.id}`)
    setError(null)
    setNotice(null)
    try {
      const created = await api.createSession(courseId, {
        presentation_id: presentation.id,
        title: presentation.title,
      })
      navigate(`/courses/${courseId}/sessions/${created.id}`)
    } catch (err) {
      if (mountedRef.current) setError(errorText(err, '课堂创建失败'))
    } finally {
      if (mountedRef.current) setBusy(null)
    }
  }

  const render = async (presentation: PresentationSummary) => {
    if (busy) return
    setBusy(`render:${presentation.id}`)
    setError(null)
    setNotice(`《${presentation.title}》正在同步渲染，请稍候…`)
    try {
      const detail = await api.renderPresentation(presentation.id)
      if (mountedRef.current) showRenderResult(detail, presentation.title)
    } catch (err) {
      if (mountedRef.current) setError(errorText(err, '课件渲染失败'))
    } finally {
      await loadPresentations()
      if (mountedRef.current) setBusy(null)
    }
  }

  const remove = async (presentation: PresentationSummary) => {
    if (busy || !window.confirm(`确定删除课件《${presentation.title}》？`)) return
    setBusy(`delete:${presentation.id}`)
    setError(null)
    setNotice(null)
    try {
      await api.deletePresentation(presentation.id)
      if (mountedRef.current) setNotice(`《${presentation.title}》已删除`)
      await loadPresentations()
    } catch (err) {
      if (mountedRef.current) setError(errorText(err, '课件删除失败'))
    } finally {
      if (mountedRef.current) setBusy(null)
    }
  }

  const uploading = busy === 'upload' || busy?.startsWith('replace:')

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="flex items-center gap-2">
          <FileUp className="h-4 w-4" />
          课程课件
        </CardTitle>
        <Button
          size="sm"
          variant="outline"
          disabled={loading || !!busy}
          onClick={() => {
            setError(null)
            setNotice(null)
            setLoading(true)
            void loadPresentations()
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          刷新
        </Button>
      </CardHeader>
      <CardContent className="space-y-4 pt-0">
        {error ? (
          <p className="rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="rounded-lg border border-primary/30 bg-primary-soft px-3 py-2 text-xs text-primary">
            {notice}
          </p>
        ) : null}

        {isOwner ? (
          <form
            className="grid items-end gap-3 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-[1fr_1fr_auto]"
            onSubmit={(event) => void upload(event)}
          >
            <Field label="课件标题" hint="留空时使用文件名">
              <Input value={title} onChange={(event) => setTitle(event.target.value)} />
            </Field>
            <Field label="PPTX 文件" hint="仅支持 .pptx，最大 100 MB">
              <Input
                ref={fileInputRef}
                required
                type="file"
                accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </Field>
            <Button type="submit" disabled={!!busy || !file}>
              <FileUp className="h-4 w-4" />
              {busy === 'upload' ? '上传中…' : '上传并渲染'}
            </Button>
            {uploading ? (
              <div className="space-y-1.5 sm:col-span-3" aria-live="polite">
                <div className="flex justify-between text-[11px] text-muted-foreground">
                  <span>{busy === 'upload' ? '正在上传课件' : '正在上传新版本'}</span>
                  <span>{uploadProgress === null ? '等待可用字节进度' : `${uploadProgress}%`}</span>
                </div>
                {uploadProgress === null ? null : (
                  <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full rounded-full bg-primary transition-[width]"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                )}
              </div>
            ) : null}
          </form>
        ) : null}

        <input
          ref={replaceInputRef}
          className="hidden"
          type="file"
          accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation"
          onChange={(event) => {
            const replacement = event.currentTarget.files?.[0]
            const target = replaceTargetRef.current
            event.currentTarget.value = ''
            if (replacement && target) void replace(target, replacement)
          }}
        />

        {loading ? (
          <p className="py-6 text-center text-xs text-muted-foreground">课件加载中…</p>
        ) : presentations.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-xs text-muted-foreground">
            还没有课程课件
          </p>
        ) : (
          <div className="divide-y divide-border rounded-lg border border-border">
            {presentations.map((presentation) => {
              const status = presentationStatus(presentation)
              return (
              <div key={presentation.id} className="space-y-2 px-4 py-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        className="text-left text-sm font-medium hover:text-primary"
                        onClick={() =>
                          navigate(`/courses/${courseId}/presentations/${presentation.id}`)
                        }
                      >
                        {presentation.title}
                      </button>
                      <Badge variant="outline">v{presentation.version}</Badge>
                      <Badge variant={status.variant}>{status.label}</Badge>
                    </div>
                    <p className="mt-1 text-[11px] text-muted-foreground">
                      {presentation.slide_count} 页 · {formatSize(presentation.size_bytes)} · 更新于{' '}
                      {new Date(presentation.updated_at).toLocaleString('zh-CN')}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {isOwner ? (
                      <Button
                        size="sm"
                        disabled={!!busy || presentation.status !== 'ready'}
                        onClick={() => void startSession(presentation)}
                        title={
                          presentation.status !== 'ready'
                            ? '课件解析完成后才能开课'
                            : '以此课件开始实时课堂'
                        }
                      >
                        <MonitorPlay className="h-3.5 w-3.5" />
                        上课
                      </Button>
                    ) : null}
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        navigate(`/courses/${courseId}/presentations/${presentation.id}`)
                      }
                    >
                      <Eye className="h-3.5 w-3.5" />
                      阅读
                    </Button>
                    <a
                      className={buttonVariants({ variant: 'outline', size: 'sm' })}
                      href={api.presentationDownloadUrl(presentation.id)}
                      download={presentation.original_name}
                    >
                      <Download className="h-3.5 w-3.5" />
                      下载
                    </a>
                    {isOwner ? (
                      <>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={!!busy}
                          onClick={() => {
                            replaceTargetRef.current = presentation
                            replaceInputRef.current?.click()
                          }}
                        >
                          <Replace className="h-3.5 w-3.5" />
                          {busy === `replace:${presentation.id}` ? '替换中…' : '替换'}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={!!busy}
                          onClick={() => void render(presentation)}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {busy === `render:${presentation.id}`
                            ? '渲染中…'
                            : presentation.render_status === 'failed'
                              ? '重试渲染'
                              : '重新渲染'}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="text-danger hover:bg-danger/10"
                          disabled={!!busy}
                          onClick={() => void remove(presentation)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          删除
                        </Button>
                      </>
                    ) : null}
                  </div>
                </div>
                {presentation.render_status === 'failed' ? (
                  <p className="text-[11px] text-danger">
                    课件处理失败，请重新上传或稍后重试。
                  </p>
                ) : presentation.render_status === 'partial' ? (
                  <p className="text-[11px] text-muted-foreground">{COMPATIBILITY_NOTICE}</p>
                ) : null}
              </div>
              )
            })}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
