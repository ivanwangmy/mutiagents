import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  BookMarked,
  BookOpen,
  Building2,
  GraduationCap,
  Library,
  ListTree,
  Search,
} from 'lucide-react'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Input, Select } from '../components/ui/input'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import { CATEGORY_LABELS } from '../types/curriculum'
import {
  KNOWLEDGE_REVIEW_STATUS_LABELS,
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type KnowledgeSearchResponse,
  type KnowledgeSource,
} from '../types/knowledge'
import type { CurriculumCatalog } from '../types/user'

function formatDate(iso: string | null): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('zh-CN')
}

/**
 * 专业知识中心：学校/学院/专业归属、已发布培养方案与课程体系、专业知识检索。
 * 全部数据来自后端真实接口；后端未提供的模块会明确说明，不填充占位内容。
 */
export function KnowledgeCenterPage() {
  const user = useAuth((state) => state.user)
  const isTeacher = user?.role === 'teacher'

  const [catalog, setCatalog] = useState<CurriculumCatalog | null>(null)
  const [versionId, setVersionId] = useState('')
  const [sources, setSources] = useState<KnowledgeSource[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [query, setQuery] = useState('')
  const [results, setResults] = useState<KnowledgeSearchResponse | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const data = await api.curriculumCatalog()
        if (cancelled) return
        setCatalog(data)
        setVersionId(data.versions[0]?.id ?? '')
        if (isTeacher) {
          const own = await api.knowledgeSources().catch(() => [] as KnowledgeSource[])
          if (!cancelled) setSources(own)
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : '知识中心加载失败')
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [isTeacher])

  const version = useMemo(
    () => catalog?.versions.find((item) => item.id === versionId) ?? catalog?.versions[0] ?? null,
    [catalog, versionId],
  )

  const groupedCourses = useMemo(() => {
    if (!version) return []
    const groups = new Map<string, typeof version.courses>()
    version.courses.forEach((course) => {
      const list = groups.get(course.category) ?? []
      list.push(course)
      groups.set(course.category, list)
    })
    return Array.from(groups.entries()).map(([category, courses]) => ({
      category,
      label: CATEGORY_LABELS[category] ?? '其他课程',
      credits: courses.reduce((sum, course) => sum + (course.credits ?? 0), 0),
      courses,
    }))
  }, [version])

  const search = async (event: FormEvent) => {
    event.preventDefault()
    const keyword = query.trim()
    if (!keyword || searching) return
    setSearching(true)
    setSearchError(null)
    try {
      setResults(await api.searchKnowledge({ q: keyword, mode: 'hybrid', limit: 8 }))
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : '知识检索失败')
    } finally {
      setSearching(false)
    }
  }

  return (
    <WorkspaceShell
      title="专业知识中心"
      description="学校、学院、专业与培养方案等专业资源，并可直接检索已审核的专业知识"
      action={
        <Button variant="outline" onClick={() => navigate('/courses')}>
          <Library className="h-4 w-4" />
          前往课程空间
        </Button>
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      {loading ? (
        <div className="space-y-3">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-[120px] rounded-xl border border-border" />
          ))}
        </div>
      ) : (
        <div className="space-y-5">
          <section className="rounded-xl border border-border bg-card p-5 shadow-card">
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
                <Building2 className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="text-block-title">我的归属</h2>
                <p className="mt-0.5 text-meta">来自平台基础数据，由管理员维护</p>
              </div>
              <Badge variant="outline">
                {catalog?.versions.length ?? 0} 个已发布培养方案
              </Badge>
            </div>
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg bg-muted/40 px-3.5 py-3">
                <p className="text-[11px] text-muted-foreground">学校</p>
                <p className="mt-1 text-[13px] font-medium">{catalog?.school_name || '—'}</p>
              </div>
              <div className="rounded-lg bg-muted/40 px-3.5 py-3">
                <p className="text-[11px] text-muted-foreground">学院</p>
                <p className="mt-1 text-[13px] font-medium">{catalog?.college_name || '—'}</p>
              </div>
              <div className="rounded-lg bg-muted/40 px-3.5 py-3">
                <p className="text-[11px] text-muted-foreground">专业</p>
                <p className="mt-1 text-[13px] font-medium">{catalog?.major_name || '未分配专业'}</p>
              </div>
            </div>
            {!catalog?.major_id ? (
              <p className="mt-3 text-[11px] leading-5 text-muted-foreground">
                当前账号尚未分配专业，培养方案与专业课程体系暂不可见，请联系平台管理员。
              </p>
            ) : null}
          </section>

          <section className="rounded-xl border border-border bg-card p-5 shadow-card">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-info/10 text-info">
                  <GraduationCap className="h-4 w-4" />
                </span>
                <div>
                  <h2 className="text-block-title">培养方案与专业课程体系</h2>
                  <p className="mt-0.5 text-meta">仅展示已发布的培养方案；先修关系图尚未接入，暂不展示</p>
                </div>
              </div>
              {catalog && catalog.versions.length > 1 ? (
                <div className="w-full sm:w-[220px]">
                  <Select value={versionId} onChange={(event) => setVersionId(event.target.value)}>
                    {catalog.versions.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.version_code} · {item.title}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : null}
            </div>

            {!version ? (
              <div className="mt-4 rounded-lg border border-dashed border-border">
                <EmptyState
                  icon={<GraduationCap className="h-4 w-4" />}
                  title="暂无已发布培养方案"
                  description="管理员发布培养方案后，这里会展示课程体系与学分要求。"
                />
              </div>
            ) : (
              <>
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <Badge variant="default">{version.version_code}</Badge>
                  <span className="text-[13px] font-medium">{version.title}</span>
                  {version.total_credits !== null ? (
                    <Badge variant="neutral">总学分 {version.total_credits}</Badge>
                  ) : null}
                  {version.duration_years ? (
                    <Badge variant="neutral">学制 {version.duration_years} 年</Badge>
                  ) : null}
                  {version.degree ? <Badge variant="neutral">{version.degree}</Badge> : null}
                  <span className="text-[11px] text-muted-foreground">
                    发布于 {formatDate(version.published_at)}
                  </span>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  {groupedCourses.map((group) => (
                    <article key={group.category} className="rounded-lg border border-border">
                      <div className="flex items-center justify-between gap-2 border-b border-border/70 bg-muted/30 px-3 py-2">
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium">
                          <ListTree className="h-3.5 w-3.5 text-muted-foreground" />
                          {group.label}
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          {group.courses.length} 门 · {group.credits} 学分
                        </span>
                      </div>
                      <ul className="divide-y divide-border/60">
                        {group.courses.slice(0, 12).map((course) => (
                          <li key={course.id} className="flex items-center justify-between gap-3 px-3 py-2">
                            <span className="min-w-0">
                              <span className="block truncate text-xs font-medium">{course.name}</span>
                              <span className="mt-0.5 block text-[10px] text-muted-foreground">
                                {course.course_code ? `${course.course_code} · ` : ''}
                                {course.suggested_term || '未设置建议学期'}
                                {course.total_hours ? ` · ${course.total_hours} 学时` : ''}
                              </span>
                            </span>
                            <span className="shrink-0 text-[11px] text-muted-foreground">
                              {course.credits !== null ? `${course.credits} 学分` : '学分待定'}
                            </span>
                          </li>
                        ))}
                      </ul>
                      {group.courses.length > 12 ? (
                        <p className="border-t border-border/60 px-3 py-1.5 text-[10px] text-muted-foreground">
                          共 {group.courses.length} 门，仅展示前 12 门
                        </p>
                      ) : null}
                    </article>
                  ))}
                </div>
                {version.courses.length === 0 ? (
                  <p className="mt-4 rounded-lg border border-dashed border-border px-3 py-6 text-center text-[11px] text-muted-foreground">
                    该培养方案尚未导入课程体系。
                  </p>
                ) : null}
              </>
            )}
          </section>

          <section className="rounded-xl border border-border bg-card p-5 shadow-card">
            <div className="flex items-start gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-success/10 text-success">
                <BookMarked className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="text-block-title">专业知识检索</h2>
                <p className="mt-0.5 text-meta">
                  检索已审核的专业知识资料；检索结果与课堂、讨论中 Agent 使用的是同一知识库
                </p>
              </div>
            </div>

            <form className="mt-4 flex flex-col gap-2 sm:flex-row" onSubmit={search}>
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="输入专业问题或关键词，例如：需求价格弹性"
                aria-label="专业知识检索"
                maxLength={300}
              />
              <Button type="submit" disabled={searching || !query.trim()}>
                <Search className="h-4 w-4" />
                {searching ? '检索中…' : '检索'}
              </Button>
            </form>

            {searchError ? <ErrorState message={searchError} className="mt-3" /> : null}

            {results ? (
              <div className="mt-4 space-y-2">
                <p className="text-[11px] text-muted-foreground">
                  {results.no_results || results.count === 0
                    ? results.message || '没有检索到相关知识，请更换关键词。'
                    : `共 ${results.count} 条结果 · ${results.mode} 检索`}
                </p>
                {results.results.map((hit) => (
                  <article
                    key={hit.chunk_id}
                    className="rounded-lg border border-border bg-muted/20 px-3.5 py-3"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[13px] font-medium">{hit.source.title}</span>
                      <Badge variant="outline">
                        {KNOWLEDGE_SOURCE_TYPE_LABELS[hit.source.source_type]}
                      </Badge>
                      {hit.course ? <Badge variant="neutral">{hit.course.name}</Badge> : null}
                      {hit.chapter ? (
                        <span className="text-[10px] text-muted-foreground">{hit.chapter.title}</span>
                      ) : null}
                    </div>
                    <p className="mt-1.5 line-clamp-3 text-[11px] leading-5 text-muted-foreground">
                      {hit.content}
                    </p>
                    {hit.knowledge_point ? (
                      <p className="mt-1 text-[10px] text-muted-foreground">
                        知识点：{hit.knowledge_point.name}
                      </p>
                    ) : null}
                  </article>
                ))}
                {results.retrieval.semantic_notice ? (
                  <p className="text-[10px] leading-4 text-muted-foreground">
                    {results.retrieval.semantic_notice}
                  </p>
                ) : null}
              </div>
            ) : (
              <p className="mt-4 rounded-md bg-muted/40 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                暂无检索结果。检索范围限于本校准许访问的已审核资料。
              </p>
            )}
          </section>

          {isTeacher ? (
            <section className="rounded-xl border border-border bg-card p-5 shadow-card">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-1.5 text-block-title">
                    <BookOpen className="h-3.5 w-3.5 text-primary" />
                    我上传的专业资料
                  </h2>
                  <p className="mt-0.5 text-meta">
                    资料经管理员审核通过后进入检索范围；上传入口位于课程空间的「知识」页
                  </p>
                </div>
                <Button size="sm" variant="outline" onClick={() => navigate('/courses')}>
                  进入课程知识
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
              {sources.length === 0 ? (
                <p className="mt-3 rounded-lg border border-dashed border-border px-3 py-6 text-center text-[11px] text-muted-foreground">
                  还没有上传专业资料。
                </p>
              ) : (
                <ul className="mt-3 divide-y divide-border/60">
                  {sources.slice(0, 6).map((source) => (
                    <li key={source.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <span className="min-w-0">
                        <span className="block truncate text-xs font-medium">{source.title}</span>
                        <span className="mt-0.5 block text-[10px] text-muted-foreground">
                          {KNOWLEDGE_SOURCE_TYPE_LABELS[source.source_type]}
                          {source.course_name ? ` · ${source.course_name}` : ''}
                          {` · ${source.chunk_count} 个片段`}
                        </span>
                      </span>
                      <Badge
                        variant={
                          source.review_status === 'approved'
                            ? 'success'
                            : source.review_status === 'rejected'
                              ? 'danger'
                              : 'warning'
                        }
                      >
                        {KNOWLEDGE_REVIEW_STATUS_LABELS[source.review_status]}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ) : null}

          <p className="text-meta">
            以上内容均来自平台真实数据接口；尚未接入的模块（如专业先修关系图、学院级资料库）不会以占位数据展示。
          </p>
        </div>
      )}
    </WorkspaceShell>
  )
}
