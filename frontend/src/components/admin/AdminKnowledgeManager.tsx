import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from 'react'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Database,
  Eye,
  FileUp,
  RefreshCw,
  XCircle,
} from 'lucide-react'
import { api } from '../../services/api'
import {
  PARSE_STATUS_LABELS,
  type AdminMajor,
  type CurriculumVersionSummary,
} from '../../types/curriculum'
import {
  KNOWLEDGE_RELATION_TYPE_LABELS,
  KNOWLEDGE_REVIEW_STATUS_LABELS,
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type KnowledgeReviewStatus,
  type KnowledgeSource,
  type KnowledgeSourceDetail,
  type KnowledgeSourceFilters,
  type KnowledgeSourceType,
} from '../../types/knowledge'
import { KnowledgeSearch } from '../knowledge/KnowledgeSearch'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from '../ui/dialog'
import { Field, Input } from '../ui/input'

const selectClass =
  'flex h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

const POINT_STATUS_LABELS: Record<string, string> = {
  draft: '草稿',
  approved: '已通过',
  archived: '已归档',
}

const LINK_STATUS_LABELS: Record<string, string> = {
  candidate: '候选',
  approved: '已通过',
  rejected: '已驳回',
}

interface SourceFilterState {
  reviewStatus: KnowledgeReviewStatus | ''
  sourceType: KnowledgeSourceType | ''
  majorId: string
  courseId: string
}

const EMPTY_FILTERS: SourceFilterState = {
  reviewStatus: '',
  sourceType: '',
  majorId: '',
  courseId: '',
}

function errorText(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback
}

function reviewVariant(status: KnowledgeReviewStatus): 'success' | 'warning' | 'danger' {
  if (status === 'approved') return 'success'
  if (status === 'rejected') return 'danger'
  return 'warning'
}

export function AdminKnowledgeManager() {
  const courseListId = useId()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [majors, setMajors] = useState<AdminMajor[]>([])
  const [sources, setSources] = useState<KnowledgeSource[]>([])
  const [filters, setFilters] = useState<SourceFilterState>(EMPTY_FILTERS)
  const [versions, setVersions] = useState<CurriculumVersionSummary[]>([])
  const [importMajorId, setImportMajorId] = useState('')
  const [importVersionId, setImportVersionId] = useState('')
  const [versionLoading, setVersionLoading] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadForm, setUploadForm] = useState<{
    title: string
    majorId: string
    courseId: string
    sourceType: Exclude<KnowledgeSourceType, 'curriculum'>
    sourceVersion: string
  }>({
    title: '',
    majorId: '',
    courseId: '',
    sourceType: 'course_material',
    sourceVersion: '',
  })

  const [detailOpen, setDetailOpen] = useState(false)
  const [detail, setDetail] = useState<KnowledgeSourceDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)

  const courseOptions = useMemo(() => {
    const options = new Map<string, string>()
    sources.forEach((source) => {
      if (source.course_id) {
        options.set(source.course_id, source.course_name ?? source.course_id)
      }
    })
    return Array.from(options, ([id, name]) => ({ id, name }))
  }, [sources])

  const publishedVersions = useMemo(
    () => versions.filter((version) => version.status === 'published'),
    [versions],
  )

  const loadSources = async (current: SourceFilterState = filters) => {
    const query: KnowledgeSourceFilters = {
      review_status: current.reviewStatus || undefined,
      source_type: current.sourceType || undefined,
      major_id: current.majorId || undefined,
      course_id: current.courseId.trim() || undefined,
    }
    setSources(await api.adminKnowledgeSources(query))
  }

  useEffect(() => {
    const bootstrap = async () => {
      try {
        const [majorList, sourceList] = await Promise.all([
          api.adminMajors(),
          api.adminKnowledgeSources(),
        ])
        setMajors(majorList)
        setSources(sourceList)
        const firstMajorId = majorList[0]?.id ?? ''
        setImportMajorId(firstMajorId)
        setUploadForm((current) => ({ ...current, majorId: firstMajorId }))
        setError(null)
      } catch (err) {
        setError(errorText(err, '知识中心数据加载失败'))
      } finally {
        setLoading(false)
      }
    }
    void bootstrap()
  }, [])

  useEffect(() => {
    if (!importMajorId) return
    let cancelled = false
    const run = async () => {
      setVersionLoading(true)
      try {
        const list = await api.adminVersions(importMajorId)
        if (cancelled) return
        setVersions(list)
        const published = list.filter((version) => version.status === 'published')
        setImportVersionId((current) =>
          published.some((version) => version.id === current)
            ? current
            : (published[0]?.id ?? ''),
        )
        setError(null)
      } catch (err) {
        if (!cancelled) setError(errorText(err, '培养方案版本加载失败'))
      } finally {
        if (!cancelled) setVersionLoading(false)
      }
    }
    void run()
    return () => {
      cancelled = true
    }
  }, [importMajorId])

  const runAction = async (
    action: () => Promise<unknown>,
    success: string,
    nextFilters: SourceFilterState = filters,
  ) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await action()
      await loadSources(nextFilters)
      setNotice(success)
    } catch (err) {
      setError(errorText(err, '操作失败'))
    } finally {
      setBusy(false)
    }
  }

  const upload = async (event: FormEvent) => {
    event.preventDefault()
    if (!uploadFile) {
      setError('请选择要上传的资料文件')
      return
    }
    if (!uploadForm.majorId && !uploadForm.courseId.trim()) {
      setError('请选择所属专业，或填写关联课程 ID')
      return
    }
    await runAction(async () => {
      await api.adminUploadKnowledgeSource({
        file: uploadFile,
        major_id: uploadForm.majorId || undefined,
        course_id: uploadForm.courseId.trim() || undefined,
        title: uploadForm.title.trim() || undefined,
        source_type: uploadForm.sourceType,
        source_version: uploadForm.sourceVersion.trim() || undefined,
      })
      setUploadOpen(false)
      setUploadFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
      setUploadForm((current) => ({
        ...current,
        title: '',
        courseId: '',
        sourceVersion: '',
      }))
    }, '资料已上传并解析，等待审核')
  }

  const importCurriculum = async (event: FormEvent) => {
    event.preventDefault()
    if (!importVersionId) return
    await runAction(
      () => api.importKnowledgeCurriculum(importVersionId),
      '已发布培养方案已导入知识中心',
    )
  }

  const openDetail = async (sourceId: string) => {
    setDetailOpen(true)
    setDetail(null)
    setDetailError(null)
    setDetailLoading(true)
    try {
      setDetail(await api.adminKnowledgeSource(sourceId))
    } catch (err) {
      setDetailError(errorText(err, '来源详情加载失败'))
    } finally {
      setDetailLoading(false)
    }
  }

  if (loading) {
    return <p className="text-sm text-muted-foreground">正在加载知识中心数据…</p>
  }

  return (
    <div className="space-y-4">
      {error ? (
        <div className="flex items-start gap-2 rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-lg border border-success/20 bg-success/10 px-3 py-2 text-xs text-success">
          {notice}
        </div>
      ) : null}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle>知识来源（{sources.length}）</CardTitle>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => void runAction(() => Promise.resolve(), '来源列表已刷新')}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                刷新
              </Button>
              <Button
                size="sm"
                onClick={() => {
                  setError(null)
                  setNotice(null)
                  setUploadOpen(true)
                }}
              >
                <FileUp className="h-3.5 w-3.5" />
                上传资料
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 pt-0">
            <form
              className="grid items-end gap-3 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-2"
              onSubmit={(event) => {
                event.preventDefault()
                setError(null)
                setNotice(null)
                void runAction(() => Promise.resolve(), '筛选已应用')
              }}
            >
              <Field label="审核状态">
                <select
                  className={selectClass}
                  value={filters.reviewStatus}
                  onChange={(event) =>
                    setFilters((current) => ({
                      ...current,
                      reviewStatus: event.target.value as KnowledgeReviewStatus | '',
                    }))
                  }
                >
                  <option value="">全部状态</option>
                  {Object.entries(KNOWLEDGE_REVIEW_STATUS_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="来源类型">
                <select
                  className={selectClass}
                  value={filters.sourceType}
                  onChange={(event) =>
                    setFilters((current) => ({
                      ...current,
                      sourceType: event.target.value as KnowledgeSourceType | '',
                    }))
                  }
                >
                  <option value="">全部类型</option>
                  {Object.entries(KNOWLEDGE_SOURCE_TYPE_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="专业">
                <select
                  className={selectClass}
                  value={filters.majorId}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, majorId: event.target.value }))
                  }
                >
                  <option value="">全部专业</option>
                  {majors.map((major) => (
                    <option key={major.id} value={major.id}>
                      {major.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="课程 ID">
                <Input
                  list={courseListId}
                  value={filters.courseId}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, courseId: event.target.value }))
                  }
                  placeholder="全部课程"
                />
              </Field>
              <div className="flex gap-2 sm:col-span-2">
                <Button type="submit" size="sm" disabled={busy}>
                  应用筛选
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => {
                    setFilters(EMPTY_FILTERS)
                    setError(null)
                    setNotice(null)
                    void runAction(
                      () => Promise.resolve(),
                      '筛选已清空',
                      EMPTY_FILTERS,
                    )
                  }}
                >
                  清空
                </Button>
              </div>
              <datalist id={courseListId}>
                {courseOptions.map((course) => (
                  <option key={course.id} value={course.id}>
                    {course.name}
                  </option>
                ))}
              </datalist>
            </form>

            {sources.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                没有匹配的知识来源，可上传资料或导入已发布培养方案
              </p>
            ) : (
              <div className="divide-y divide-border rounded-lg border border-border">
                {sources.map((source) => (
                  <div key={source.id} className="space-y-2 px-4 py-3">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                          <Badge variant="outline">
                            {KNOWLEDGE_SOURCE_TYPE_LABELS[source.source_type] ??
                              source.source_type}
                          </Badge>
                          <Badge variant={reviewVariant(source.review_status)}>
                            {KNOWLEDGE_REVIEW_STATUS_LABELS[source.review_status]}
                          </Badge>
                          <Badge variant={source.parse_status === 'failed' ? 'danger' : 'outline'}>
                            {PARSE_STATUS_LABELS[source.parse_status] ?? source.parse_status}
                          </Badge>
                        </div>
                        <h4 className="text-sm font-medium">{source.title}</h4>
                        <p className="mt-1 text-[11px] text-muted-foreground">
                          {source.major_name ?? '未标注专业'} ·{' '}
                          {source.course_name ?? '未关联教学班'}
                          {source.source_version ? ` · 版本 ${source.source_version}` : ''}
                        </p>
                      </div>
                      <div className="flex flex-wrap justify-end gap-1.5">
                        <Button size="sm" variant="ghost" onClick={() => void openDetail(source.id)}>
                          <Eye className="h-3.5 w-3.5" />
                          详情
                        </Button>
                        {source.review_status !== 'approved' ? (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy || source.parse_status !== 'parsed'}
                            onClick={() =>
                              void runAction(
                                () => api.reviewKnowledgeSource(source.id, 'approved'),
                                `已通过「${source.title}」`,
                              )
                            }
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            通过
                          </Button>
                        ) : null}
                        {source.review_status !== 'rejected' ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-danger hover:bg-danger/10"
                            disabled={busy}
                            onClick={() =>
                              void runAction(
                                () => api.reviewKnowledgeSource(source.id, 'rejected'),
                                `已驳回「${source.title}」`,
                              )
                            }
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            驳回
                          </Button>
                        ) : null}
                      </div>
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      {source.original_name ?? '培养方案导入'} · {source.chapter_count} 章 ·{' '}
                      {source.point_count} 个知识点 · {source.chunk_count} 个片段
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
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <Database className="h-4 w-4" />
              导入已发布培养方案
            </CardTitle>
            <p className="text-xs leading-5 text-muted-foreground">
              将已发布版本中的课程、知识点和先修关联导入知识中心。
            </p>
          </CardHeader>
          <CardContent className="pt-0">
            <form className="space-y-3" onSubmit={(event) => void importCurriculum(event)}>
              <Field label="专业">
                <select
                  className={selectClass}
                  value={importMajorId}
                  onChange={(event) => {
                    const value = event.target.value
                    setImportMajorId(value)
                    if (!value) {
                      setVersions([])
                      setImportVersionId('')
                    }
                  }}
                >
                  <option value="">请选择专业</option>
                  {majors.map((major) => (
                    <option key={major.id} value={major.id}>
                      {major.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="已发布版本">
                <select
                  className={selectClass}
                  disabled={versionLoading || publishedVersions.length === 0}
                  value={importVersionId}
                  onChange={(event) => setImportVersionId(event.target.value)}
                >
                  <option value="">
                    {versionLoading ? '加载中…' : '请选择版本'}
                  </option>
                  {publishedVersions.map((version) => (
                    <option key={version.id} value={version.id}>
                      {version.version_code} · {version.title}
                    </option>
                  ))}
                </select>
              </Field>
              {!versionLoading && importMajorId && publishedVersions.length === 0 ? (
                <p className="text-[11px] text-warning">该专业暂无已发布版本。</p>
              ) : null}
              <Button
                type="submit"
                className="w-full"
                disabled={busy || versionLoading || !importVersionId}
              >
                <BookOpen className="h-4 w-4" />
                导入知识中心
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <KnowledgeSearch
        showScopeFilters
        majors={majors}
        sources={sources}
        title="全局知识检索"
        description="管理员可按专业、课程、来源与审核状态核对检索结果。"
      />

      <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
        <DialogContent className="left-1/2 top-1/2 max-h-[86vh] w-[min(620px,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl p-5">
          <DialogTitle>上传知识资料</DialogTitle>
          <DialogDescription>
            支持 PDF、DOCX、XLSX、TXT、MD；上传后需管理员审核通过才可检索。
          </DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void upload(event)}>
            {error ? (
              <p className="rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
                {error}
              </p>
            ) : null}
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="资料标题" hint="留空时使用文件名">
                <Input
                  value={uploadForm.title}
                  onChange={(event) =>
                    setUploadForm((current) => ({ ...current, title: event.target.value }))
                  }
                />
              </Field>
              <Field label="版本标识">
                <Input
                  placeholder="如：2026 春季"
                  value={uploadForm.sourceVersion}
                  onChange={(event) =>
                    setUploadForm((current) => ({
                      ...current,
                      sourceVersion: event.target.value,
                    }))
                  }
                />
              </Field>
              <Field label="所属专业">
                <select
                  className={selectClass}
                  value={uploadForm.majorId}
                  onChange={(event) =>
                    setUploadForm((current) => ({ ...current, majorId: event.target.value }))
                  }
                >
                  <option value="">不指定（关联课程时自动确定）</option>
                  {majors.map((major) => (
                    <option key={major.id} value={major.id}>
                      {major.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="来源类型">
                <select
                  className={selectClass}
                  value={uploadForm.sourceType}
                  onChange={(event) =>
                    setUploadForm((current) => ({
                      ...current,
                      sourceType: event.target.value as Exclude<
                        KnowledgeSourceType,
                        'curriculum'
                      >,
                    }))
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
            </div>
            <Field label="关联课程 ID（可选）" hint="填写后以后端课程所属专业为准">
              <Input
                list={courseListId}
                value={uploadForm.courseId}
                onChange={(event) =>
                  setUploadForm((current) => ({ ...current, courseId: event.target.value }))
                }
                placeholder="可填写教学班 ID"
              />
            </Field>
            <Field label="资料文件">
              <Input
                ref={fileInputRef}
                required
                type="file"
                accept=".pdf,.docx,.xlsx,.txt,.md"
                onChange={(event) => setUploadFile(event.target.files?.[0] ?? null)}
              />
            </Field>
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setUploadOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={busy || !uploadFile}>
                <FileUp className="h-4 w-4" />
                {busy ? '上传中…' : '上传并解析'}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="left-1/2 top-1/2 max-h-[86vh] w-[min(760px,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl p-5">
          <DialogTitle>知识来源详情</DialogTitle>
          <DialogDescription>查看解析章节、知识点及关联依据。</DialogDescription>
          {detailLoading ? (
            <p className="py-10 text-center text-sm text-muted-foreground">详情加载中…</p>
          ) : detailError ? (
            <p className="py-8 text-center text-sm text-danger">{detailError}</p>
          ) : detail ? (
            <div className="mt-4 space-y-5">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h4 className="text-sm font-semibold">{detail.title}</h4>
                  <Badge variant={reviewVariant(detail.review_status)}>
                    {KNOWLEDGE_REVIEW_STATUS_LABELS[detail.review_status]}
                  </Badge>
                  <Badge variant="outline">
                    {KNOWLEDGE_SOURCE_TYPE_LABELS[detail.source_type]}
                  </Badge>
                </div>
                <p className="mt-2 text-xs leading-5 text-muted-foreground">
                  {detail.major_name ?? '未标注专业'} · {detail.course_name ?? '未关联教学班'}
                  <br />
                  {detail.original_name ?? '培养方案导入'} · {detail.chapter_count} 章 ·{' '}
                  {detail.point_count} 个知识点 · {detail.chunk_count} 个片段
                  {detail.reviewed_at
                    ? ` · 审核于 ${new Date(detail.reviewed_at).toLocaleString('zh-CN')}`
                    : ''}
                </p>
                {detail.parse_error ? (
                  <p className="mt-2 rounded-lg bg-danger/10 px-3 py-2 text-xs text-danger">
                    解析失败：{detail.parse_error}
                  </p>
                ) : null}
              </div>

              <section>
                <h4 className="mb-2 text-xs font-semibold">章节（{detail.chapters.length}）</h4>
                {detail.chapters.length === 0 ? (
                  <p className="text-xs text-muted-foreground">暂无章节</p>
                ) : (
                  <div className="divide-y divide-border rounded-lg border border-border">
                    {detail.chapters.map((chapter) => (
                      <div
                        key={chapter.id}
                        className="flex items-center justify-between gap-3 px-3 py-2 text-xs"
                      >
                        <span>
                          {chapter.ordinal}. {chapter.title}
                        </span>
                        <span className="shrink-0 text-muted-foreground">
                          {chapter.page_from
                            ? `第 ${chapter.page_from}${chapter.page_to && chapter.page_to !== chapter.page_from ? `–${chapter.page_to}` : ''} 页`
                            : '页码未标注'}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section>
                <h4 className="mb-2 text-xs font-semibold">知识点（{detail.points.length}）</h4>
                {detail.points.length === 0 ? (
                  <p className="text-xs text-muted-foreground">暂无结构化知识点</p>
                ) : (
                  <div className="space-y-2">
                    {detail.points.map((point) => (
                      <details key={point.id} className="rounded-lg border border-border px-3 py-2">
                        <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-xs">
                          <span className="font-medium">{point.name}</span>
                          <Badge variant={point.status === 'approved' ? 'success' : 'outline'}>
                            {POINT_STATUS_LABELS[point.status] ?? point.status}
                          </Badge>
                          {point.source_page ? (
                            <span className="text-muted-foreground">第 {point.source_page} 页</span>
                          ) : null}
                        </summary>
                        {point.definition || point.content ? (
                          <div className="mt-2 space-y-2 border-t border-border pt-2 text-xs leading-5">
                            {point.definition ? <p>{point.definition}</p> : null}
                            {point.content ? (
                              <p className="whitespace-pre-wrap text-muted-foreground">
                                {point.content}
                              </p>
                            ) : null}
                          </div>
                        ) : null}
                      </details>
                    ))}
                  </div>
                )}
              </section>

              <section>
                <h4 className="mb-2 text-xs font-semibold">知识关联（{detail.links.length}）</h4>
                {detail.links.length === 0 ? (
                  <p className="text-xs text-muted-foreground">暂无知识关联</p>
                ) : (
                  <div className="space-y-2">
                    {detail.links.map((link) => (
                      <div
                        key={link.id}
                        className="rounded-lg border border-border px-3 py-2 text-xs leading-5"
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span>{link.from_point_name ?? link.from_point_id}</span>
                          <Badge variant="outline">
                            {KNOWLEDGE_RELATION_TYPE_LABELS[link.relation_type] ??
                              link.relation_type}
                          </Badge>
                          <span>{link.to_point_name ?? link.to_point_id}</span>
                          <Badge variant={link.status === 'approved' ? 'success' : 'outline'}>
                            {LINK_STATUS_LABELS[link.status] ?? link.status}
                          </Badge>
                        </div>
                        {link.evidence ? (
                          <p className="mt-1 whitespace-pre-wrap text-muted-foreground">
                            依据：{link.evidence}
                          </p>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
