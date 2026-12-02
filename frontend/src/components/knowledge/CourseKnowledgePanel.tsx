import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { FileUp, RefreshCw } from 'lucide-react'
import { api } from '../../services/api'
import { PARSE_STATUS_LABELS } from '../../types/curriculum'
import {
  KNOWLEDGE_REVIEW_STATUS_LABELS,
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type KnowledgeReviewStatus,
  type KnowledgeSource,
  type KnowledgeSourceType,
} from '../../types/knowledge'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import { Field, Input } from '../ui/input'
import { KnowledgeSearch } from './KnowledgeSearch'

const selectClass =
  'flex h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

function errorText(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback
}

function reviewVariant(status: KnowledgeReviewStatus): 'success' | 'warning' | 'danger' {
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'warning'
}

export function CourseKnowledgePanel({
  courseId,
  canUpload,
}: {
  courseId: string
  canUpload: boolean
}) {
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [sources, setSources] = useState<KnowledgeSource[]>([])
  const [sourcesLoading, setSourcesLoading] = useState(canUpload)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [sourceType, setSourceType] =
    useState<Exclude<KnowledgeSourceType, 'curriculum'>>('course_material')
  const [sourceVersion, setSourceVersion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const loadSources = useCallback(async () => {
    if (!canUpload) return
    setSourcesLoading(true)
    try {
      const list = await api.knowledgeSources()
      setSources(list.filter((source) => source.course_id === courseId))
      setError(null)
    } catch (err) {
      setError(errorText(err, '本人上传来源加载失败'))
    } finally {
      setSourcesLoading(false)
    }
  }, [canUpload, courseId])

  useEffect(() => {
    if (!canUpload) return
    let cancelled = false
    const run = async () => {
      try {
        const list = await api.knowledgeSources()
        if (cancelled) return
        setSources(list.filter((source) => source.course_id === courseId))
        setError(null)
      } catch (err) {
        if (!cancelled) setError(errorText(err, '本人上传来源加载失败'))
      } finally {
        if (!cancelled) setSourcesLoading(false)
      }
    }
    void run()
    return () => {
      cancelled = true
    }
  }, [canUpload, courseId])

  const upload = async (event: FormEvent) => {
    event.preventDefault()
    if (!file) {
      setError('请选择要上传的课程资料')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await api.uploadKnowledgeSource({
        file,
        course_id: courseId,
        title: title.trim() || undefined,
        source_type: sourceType,
        source_version: sourceVersion.trim() || undefined,
      })
      setFile(null)
      setTitle('')
      setSourceVersion('')
      setSourceType('course_material')
      if (fileInputRef.current) fileInputRef.current.value = ''
      await loadSources()
      setNotice('资料已上传并解析，等待管理员审核')
    } catch (err) {
      setError(errorText(err, '课程资料上传失败'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <KnowledgeSearch
        fixedCourseId={courseId}
        title="本课程知识检索"
        description="检索当前账号可见的本课程已审核知识，结果附来源、页码和关联依据。"
      />

      {canUpload ? (
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle className="flex items-center gap-2">
              <FileUp className="h-4 w-4" />
              教师课程资料
            </CardTitle>
            <Button
              size="sm"
              variant="outline"
              disabled={sourcesLoading || busy}
              onClick={() => void loadSources()}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              刷新状态
            </Button>
          </CardHeader>
          <CardContent className="space-y-4 pt-0">
            {error ? (
              <p className="rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
                {error}
              </p>
            ) : null}
            {notice ? (
              <p className="rounded-lg border border-success/20 bg-success/10 px-3 py-2 text-xs text-success">
                {notice}
              </p>
            ) : null}

            <form
              className="grid items-end gap-3 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-2"
              onSubmit={(event) => void upload(event)}
            >
              <Field label="资料标题" hint="留空时使用文件名">
                <Input value={title} onChange={(event) => setTitle(event.target.value)} />
              </Field>
              <Field label="版本标识">
                <Input
                  placeholder="如：2026 春季"
                  value={sourceVersion}
                  onChange={(event) => setSourceVersion(event.target.value)}
                />
              </Field>
              <Field label="来源类型">
                <select
                  className={selectClass}
                  value={sourceType}
                  onChange={(event) =>
                    setSourceType(
                      event.target.value as Exclude<KnowledgeSourceType, 'curriculum'>,
                    )
                  }
                >
                  {Object.entries(KNOWLEDGE_SOURCE_TYPE_LABELS)
                    .filter(([value]) => value !== 'curriculum')
                    .map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                </select>
              </Field>
              <Field label="资料文件" hint="支持 PDF、DOCX、XLSX、TXT、MD">
                <Input
                  ref={fileInputRef}
                  required
                  type="file"
                  accept=".pdf,.docx,.xlsx,.txt,.md"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </Field>
              <div className="sm:col-span-2">
                <Button type="submit" disabled={busy || !file}>
                  <FileUp className="h-4 w-4" />
                  {busy ? '上传中…' : '上传到本课程'}
                </Button>
              </div>
            </form>

            <div>
              <h4 className="mb-2 text-xs font-semibold">本人上传来源（本课程）</h4>
              {sourcesLoading ? (
                <p className="py-4 text-xs text-muted-foreground">来源状态加载中…</p>
              ) : sources.length === 0 ? (
                <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-xs text-muted-foreground">
                  还没有上传本课程资料
                </p>
              ) : (
                <div className="divide-y divide-border rounded-lg border border-border">
                  {sources.map((source) => (
                    <div key={source.id} className="space-y-1.5 px-3 py-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-xs font-medium">{source.title}</p>
                        <Badge variant={reviewVariant(source.review_status)}>
                          {KNOWLEDGE_REVIEW_STATUS_LABELS[source.review_status]}
                        </Badge>
                        <Badge variant={source.parse_status === 'failed' ? 'danger' : 'outline'}>
                          {PARSE_STATUS_LABELS[source.parse_status] ?? source.parse_status}
                        </Badge>
                        <Badge variant="outline">
                          {KNOWLEDGE_SOURCE_TYPE_LABELS[source.source_type]}
                        </Badge>
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        {source.original_name}
                        {source.source_version ? ` · 版本 ${source.source_version}` : ''} ·{' '}
                        {source.chapter_count} 章 · {source.chunk_count} 个片段
                        {source.created_at
                          ? ` · ${new Date(source.created_at).toLocaleString('zh-CN')}`
                          : ''}
                      </p>
                      {source.parse_error ? (
                        <p className="rounded-lg bg-danger/10 px-3 py-2 text-[11px] text-danger">
                          解析失败：{source.parse_error}
                        </p>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
