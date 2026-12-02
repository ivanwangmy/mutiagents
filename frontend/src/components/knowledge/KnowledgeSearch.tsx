import { useId, useMemo, useState, type FormEvent } from 'react'
import { AlertTriangle, BookOpen, Link2, Search } from 'lucide-react'
import { api } from '../../services/api'
import type { AdminMajor } from '../../types/curriculum'
import {
  KNOWLEDGE_RELATION_TYPE_LABELS,
  KNOWLEDGE_REVIEW_STATUS_LABELS,
  KNOWLEDGE_SEARCH_MODE_LABELS,
  KNOWLEDGE_SEARCH_SORT_LABELS,
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type KnowledgeReviewStatus,
  type KnowledgeSearchMode,
  type KnowledgeSearchResponse,
  type KnowledgeSearchSort,
  type KnowledgeSource,
  type KnowledgeSourceType,
} from '../../types/knowledge'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import { Field, Input } from '../ui/input'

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

interface KnowledgeSearchProps {
  fixedCourseId?: string
  fixedMajorId?: string
  fixedSchoolId?: string
  majors?: AdminMajor[]
  sources?: KnowledgeSource[]
  showScopeFilters?: boolean
  title?: string
  description?: string
}

export function KnowledgeSearch({
  fixedCourseId,
  fixedMajorId,
  fixedSchoolId,
  majors = [],
  sources = [],
  showScopeFilters = false,
  title = '知识检索',
  description = '检索结果保留来源、页码和关联依据，便于核对原文。',
}: KnowledgeSearchProps) {
  const courseListId = useId()
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<KnowledgeSearchMode>('hybrid')
  const [sort, setSort] = useState<KnowledgeSearchSort>('relevance')
  const [limit, setLimit] = useState('10')
  const [minScore, setMinScore] = useState('0.12')
  const [majorId, setMajorId] = useState('')
  const [courseId, setCourseId] = useState('')
  const [sourceId, setSourceId] = useState('')
  const [sourceType, setSourceType] = useState<KnowledgeSourceType | ''>('')
  const [reviewStatus, setReviewStatus] = useState<KnowledgeReviewStatus>('approved')
  const [response, setResponse] = useState<KnowledgeSearchResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const courseOptions = useMemo(() => {
    const options = new Map<string, string>()
    sources.forEach((source) => {
      if (source.course_id) {
        options.set(source.course_id, source.course_name ?? source.course_id)
      }
    })
    return Array.from(options, ([id, name]) => ({ id, name }))
  }, [sources])

  const search = async (event: FormEvent) => {
    event.preventDefault()
    const q = query.trim()
    if (!q) return
    setLoading(true)
    setError(null)
    setResponse(null)
    try {
      setResponse(
        await api.searchKnowledge({
          q,
          mode,
          sort,
          limit: Number(limit),
          min_score: Number(minScore),
          school_id: fixedSchoolId || undefined,
          major_id: fixedMajorId || majorId || undefined,
          course_id: fixedCourseId || courseId.trim() || undefined,
          source_id: sourceId || undefined,
          source_type: sourceType || undefined,
          review_status: showScopeFilters ? reviewStatus : undefined,
        }),
      )
    } catch (err) {
      setError(errorText(err, '知识检索失败'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <BookOpen className="h-4 w-4" />
            {title}
          </CardTitle>
          {response ? (
            <span className="text-xs text-muted-foreground">{response.count} 条结果</span>
          ) : null}
        </div>
        <p className="text-xs text-muted-foreground">{description}</p>
      </CardHeader>
      <CardContent className="space-y-4 pt-0">
        <form className="space-y-3" onSubmit={(event) => void search(event)}>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input
              required
              maxLength={300}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="输入知识概念、问题或关键词"
              aria-label="知识检索内容"
            />
            <Button type="submit" disabled={loading || !query.trim()} className="sm:w-24">
              <Search className="h-4 w-4" />
              {loading ? '检索中' : '检索'}
            </Button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="检索方式">
              <select
                className={selectClass}
                value={mode}
                onChange={(event) => setMode(event.target.value as KnowledgeSearchMode)}
              >
                {Object.entries(KNOWLEDGE_SEARCH_MODE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="排序">
              <select
                className={selectClass}
                value={sort}
                onChange={(event) => setSort(event.target.value as KnowledgeSearchSort)}
              >
                {Object.entries(KNOWLEDGE_SEARCH_SORT_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="结果数量">
              <select
                className={selectClass}
                value={limit}
                onChange={(event) => setLimit(event.target.value)}
              >
                <option value="5">5 条</option>
                <option value="10">10 条</option>
                <option value="20">20 条</option>
              </select>
            </Field>
            <Field label="最低相关度">
              <Input
                type="number"
                min={0}
                max={1}
                step={0.01}
                required
                value={minScore}
                onChange={(event) => setMinScore(event.target.value)}
              />
            </Field>
          </div>

          {showScopeFilters ? (
            <div className="grid gap-3 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-2 lg:grid-cols-3">
              {!fixedMajorId ? (
                <Field label="专业">
                  <select
                    className={selectClass}
                    value={majorId}
                    onChange={(event) => setMajorId(event.target.value)}
                  >
                    <option value="">全部专业</option>
                    {majors.map((major) => (
                      <option key={major.id} value={major.id}>
                        {major.name}
                      </option>
                    ))}
                  </select>
                </Field>
              ) : null}
              {!fixedCourseId ? (
                <Field label="课程 ID" hint="可选择已有来源课程，或输入教学班 ID">
                  <Input
                    list={courseListId}
                    value={courseId}
                    onChange={(event) => setCourseId(event.target.value)}
                    placeholder="全部课程"
                  />
                  <datalist id={courseListId}>
                    {courseOptions.map((course) => (
                      <option key={course.id} value={course.id}>
                        {course.name}
                      </option>
                    ))}
                  </datalist>
                </Field>
              ) : null}
              <Field label="知识来源">
                <select
                  className={selectClass}
                  value={sourceId}
                  onChange={(event) => setSourceId(event.target.value)}
                >
                  <option value="">全部来源</option>
                  {sources.map((source) => (
                    <option key={source.id} value={source.id}>
                      {source.title}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="来源类型">
                <select
                  className={selectClass}
                  value={sourceType}
                  onChange={(event) =>
                    setSourceType(event.target.value as KnowledgeSourceType | '')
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
              <Field label="审核状态">
                <select
                  className={selectClass}
                  value={reviewStatus}
                  onChange={(event) =>
                    setReviewStatus(event.target.value as KnowledgeReviewStatus)
                  }
                >
                  {Object.entries(KNOWLEDGE_REVIEW_STATUS_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          ) : null}
        </form>

        {error ? (
          <div className="flex items-start gap-2 rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {error}
          </div>
        ) : null}

        {response ? (
          <>
            <div
              className={`rounded-lg border px-3 py-2 text-xs ${
                response.unknown
                  ? 'border-warning/20 bg-warning/10 text-warning'
                  : 'border-border bg-muted/30 text-muted-foreground'
              }`}
            >
              {response.unknown ? <span className="font-medium">知识库未知：</span> : null}
              {response.message}
            </div>

            {response.retrieval.semantic_notice ||
            response.retrieval.fallback_reason ||
            (!response.retrieval.pgvector_enabled && response.mode !== 'keyword') ? (
              <div className="space-y-1 rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] leading-5 text-warning">
                <p className="font-medium">检索能力提示</p>
                {response.retrieval.semantic_notice ? (
                  <p>{response.retrieval.semantic_notice}</p>
                ) : null}
                {response.retrieval.fallback_reason ? (
                  <p>{response.retrieval.fallback_reason}</p>
                ) : null}
                {!response.retrieval.pgvector_enabled && response.mode !== 'keyword' ? (
                  <p>pgvector 当前未启用，语义结果由后端可用方案生成。</p>
                ) : null}
              </div>
            ) : null}

            {response.results.length > 0 ? (
              <div className="space-y-3">
                {response.results.map((hit) => {
                  const page = hit.location.page ?? hit.chapter?.page_from
                  return (
                    <article
                      key={hit.chunk_id}
                      className="space-y-3 rounded-lg border border-border p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline">
                              {KNOWLEDGE_SOURCE_TYPE_LABELS[hit.source.source_type] ??
                                hit.source.source_type}
                            </Badge>
                            <Badge variant={reviewVariant(hit.source.review_status)}>
                              {KNOWLEDGE_REVIEW_STATUS_LABELS[hit.source.review_status]}
                            </Badge>
                            <Badge variant={hit.trust_status === 'approved' ? 'success' : 'warning'}>
                              {hit.trust_status === 'approved' ? '已核验' : '待核验'}
                            </Badge>
                          </div>
                          <h4 className="text-sm font-semibold">{hit.source.title}</h4>
                          <p className="mt-1 text-[11px] text-muted-foreground">
                            {hit.source.source_version
                              ? `版本 ${hit.source.source_version} · `
                              : ''}
                            {hit.source.original_name ?? '无原始文件名'}
                          </p>
                        </div>
                        <div className="text-right text-[11px] text-muted-foreground">
                          <p className="font-mono text-sm text-foreground">
                            {hit.score.toFixed(3)}
                          </p>
                          <p>
                            关键词 {hit.keyword_score.toFixed(3)} · 语义{' '}
                            {hit.semantic_score.toFixed(3)}
                          </p>
                        </div>
                      </div>

                      <p className="whitespace-pre-wrap text-sm leading-6 text-foreground/90">
                        {hit.content}
                      </p>

                      <div className="flex flex-wrap gap-x-4 gap-y-1 rounded-lg bg-muted/40 px-3 py-2 text-[11px] text-muted-foreground">
                        <span>
                          课程：{hit.course?.name ?? '未关联课程'}
                          {hit.course?.class_name ? `（${hit.course.class_name}）` : ''}
                        </span>
                        <span>
                          章节：{hit.chapter ? `${hit.chapter.ordinal}. ${hit.chapter.title}` : '未分章'}
                        </span>
                        <span>{page ? `第 ${page} 页` : '页码未标注'}</span>
                        <span>片段 {hit.location.chunk_index + 1}</span>
                      </div>

                      {hit.knowledge_point ? (
                        <div className="rounded-lg border border-primary/20 bg-primary-soft/50 px-3 py-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="text-xs font-medium">
                              知识点：{hit.knowledge_point.name}
                            </p>
                            <Badge variant="outline">{hit.knowledge_point.status}</Badge>
                          </div>
                          {hit.knowledge_point.definition ? (
                            <p className="mt-1 whitespace-pre-wrap text-xs leading-5 text-muted-foreground">
                              {hit.knowledge_point.definition}
                            </p>
                          ) : null}
                        </div>
                      ) : null}

                      {hit.related_points.length > 0 ? (
                        <details className="rounded-lg border border-border px-3 py-2 text-xs">
                          <summary className="flex cursor-pointer items-center gap-1.5 font-medium">
                            <Link2 className="h-3.5 w-3.5" />
                            关联知识点（{hit.related_points.length}）
                          </summary>
                          <div className="mt-2 space-y-2 border-t border-border pt-2">
                            {hit.related_points.map((point) => (
                              <div key={`${point.id}-${point.direction}`} className="space-y-1">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="font-medium">{point.name}</span>
                                  <Badge variant="outline">
                                    {point.direction === 'outgoing' ? '关联至' : '关联自'} ·{' '}
                                    {KNOWLEDGE_RELATION_TYPE_LABELS[point.relation_type] ??
                                      point.relation_type}
                                  </Badge>
                                  {point.cross_course ? <Badge>跨课程</Badge> : null}
                                  {point.course_name ? (
                                    <span className="text-muted-foreground">{point.course_name}</span>
                                  ) : null}
                                </div>
                                <p className="whitespace-pre-wrap leading-5 text-muted-foreground">
                                  依据：{point.evidence}
                                </p>
                              </div>
                            ))}
                          </div>
                        </details>
                      ) : null}
                    </article>
                  )
                })}
              </div>
            ) : null}
          </>
        ) : null}
      </CardContent>
    </Card>
  )
}
