import { useCallback, useEffect, useState } from 'react'
import { BarChart3, BookOpen, Info, RefreshCw, Sparkles } from 'lucide-react'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { EmptyState, LoadingState } from '../components/ui/states'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import { useAuth } from '../store/auth'
import { useClassroomStore } from '../store/classroom'
import {
  MASTERY_LABELS,
  type AnalyticsSnapshot,
  type CrossCourseAnalytics,
  type MasteryLevel,
} from '../types/learning'

function masteryVariant(level: MasteryLevel): 'success' | 'info' | 'warning' | 'danger' | 'neutral' {
  switch (level) {
    case 'proficient': return 'success'
    case 'developing': return 'info'
    case 'emerging': return 'warning'
    case 'needs_support': return 'danger'
    default: return 'neutral'
  }
}

function EvidenceDrawer({ snapshot, onClose }: { snapshot: AnalyticsSnapshot; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div
        className="h-full w-full max-w-md overflow-y-auto border-l border-border bg-card p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold">结论依据</h3>
          <Button variant="ghost" size="sm" onClick={onClose}>关闭</Button>
        </div>
        <p className="mt-3 text-xs leading-6 text-foreground">{snapshot.conclusion ?? '（数据不足）'}</p>
        <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-lg border border-border p-2"><span className="text-muted-foreground">有效证据</span><div className="mt-1 text-sm">{snapshot.evidence_count}</div></div>
          <div className="rounded-lg border border-border p-2"><span className="text-muted-foreground">覆盖率</span><div className="mt-1 text-sm">{Math.round(snapshot.coverage_rate * 100)}%</div></div>
          <div className="rounded-lg border border-border p-2"><span className="text-muted-foreground">涉及学生</span><div className="mt-1 text-sm">{snapshot.student_count}</div></div>
          <div className="rounded-lg border border-border p-2"><span className="text-muted-foreground">生成时间</span><div className="mt-1 text-xs">{snapshot.generated_at ? new Date(snapshot.generated_at).toLocaleString('zh-CN') : '—'}</div></div>
        </div>
        <div className="mt-4">
          <p className="text-xs font-medium">证据 ID（可追溯原始消息）</p>
          <div className="mt-2 flex flex-wrap gap-1">
            {snapshot.evidence_ids.length ? snapshot.evidence_ids.map((id) => (
              <Badge key={id} variant="outline" className="font-mono">{id.slice(0, 12)}…</Badge>
            )) : <span className="text-xs text-muted-foreground">无</span>}
          </div>
        </div>
        {snapshot.main_error_types.length ? (
          <div className="mt-4">
            <p className="text-xs font-medium">主要错误类型</p>
            <div className="mt-2 flex flex-wrap gap-1">
              {snapshot.main_error_types.map((t) => <Badge key={t} variant="warning">{t}</Badge>)}
            </div>
          </div>
        ) : null}
        <div className="mt-4 border-t border-border pt-3 text-[11px] text-muted-foreground">
          分析版本 {snapshot.analysis_version ?? '—'} · 提示词版本 {snapshot.prompt_version ?? '—'} · 模型 {snapshot.model_version ?? '—'}
        </div>
      </div>
    </div>
  )
}

export function StudentLearningPage() {
  const user = useAuth((state) => state.user)
  const [data, setData] = useState<CrossCourseAnalytics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<AnalyticsSnapshot | null>(null)
  const [snapshots, setSnapshots] = useState<AnalyticsSnapshot[]>([])

  const load = useCallback(() => {
    setLoading(true)
    api.analyticsMyAllCourses()
      .then((res) => { setData(res); setError(null) })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : '学情加载失败'))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => { load() }, [load])

  const openTrends = (courseId: string) => {
    api.analyticsMyTrends(courseId)
      .then((res) => setSnapshots(res.snapshots))
      .catch(() => setSnapshots([]))
  }

  const chatWithMia = async () => {
    await useClassroomStore
      .getState()
      .startConversation(['mia'], '个人学情分析', undefined, '个人学情分析')
    navigate('/discussions')
  }

  const courseIds = data ? Object.keys(data.courses) : []
  const totalEvidence = data ? Object.values(data.courses).reduce((sum, c) => sum + (c.total || 0), 0) : 0

  return (
    <WorkspaceShell
      title="整体学情"
      description="基于真实学习证据的跨课程画像；参与次数不等于掌握程度，所有结论可追溯"
    >
      <div className="mb-4 flex items-center justify-between">
        <p className="text-xs text-muted-foreground">
          {data ? `已加入 ${data.course_count} 门课程 · 累计 ${totalEvidence} 条有效证据` : '正在读取学习数据'}
        </p>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={load}><RefreshCw className="mr-1 h-3.5 w-3.5" />刷新</Button>
          <Button size="sm" onClick={() => void chatWithMia()}><Sparkles className="mr-1 h-3.5 w-3.5" />和 Mia 讨论学情</Button>
        </div>
      </div>

      {error ? (
        <div className="mb-4 rounded-lg border border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">{error}</div>
      ) : null}

      {loading ? <LoadingState /> : !data || courseIds.length === 0 ? (
        <Card>
          <CardContent className="p-0">
            <EmptyState
              icon={<Sparkles className="h-5 w-5" />}
              title="正在积累学习数据"
              description="目前还没有足够的学习记录形成可靠分析。随着你参与课堂讨论和学习活动，Mia 会逐步建立你的个人学习画像。"
              action={<Button size="sm" onClick={() => navigate('/courses')}>进入课程学习</Button>}
            />
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {courseIds.map((cid) => {
              const bundle = data.courses[cid]
              const items = bundle.items || []
              return (
                <Card key={cid} className="cursor-pointer transition-colors hover:border-primary/40"
                  onClick={() => { openTrends(cid); navigate(`/courses/${cid}`) }}>
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-[13px]">
                      <BookOpen className="h-4 w-4 text-muted-foreground" />
                      <span className="truncate">{cid.slice(0, 12)}…</span>
                      <Badge variant={items.length ? 'info' : 'neutral'} className="ml-auto">
                        {items.length ? `${items.length} 条证据` : '数据不足'}
                      </Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="pt-0">
                    <p className="text-xs text-muted-foreground">点击查看该课程单科学情</p>
                  </CardContent>
                </Card>
              )
            })}
          </div>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-[13px]">
                <Info className="h-4 w-4 text-muted-foreground" />如何阅读这份学情
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 text-xs leading-6 text-muted-foreground">
              <p>· 掌握状态基于独立作答、结果证据与多次表现综合判定，不因一次错误或一次正确下结论。</p>
              <p>· 「初步接触 / 正在形成 / 掌握较好 / 需要支持」是状态而非百分制分数。</p>
              <p>· 点击任一条 Mia 结论可查看证据 ID、覆盖率、主要错误与生成版本。</p>
            </CardContent>
          </Card>

          {snapshots.length ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-[13px]">
                  <BarChart3 className="h-4 w-4 text-muted-foreground" />最近分析结论
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {snapshots.slice(0, 8).map((s) => (
                  <button key={s.id} onClick={() => setSelected(s)}
                    className="flex w-full items-center justify-between rounded-lg border border-border px-3 py-2 text-left text-xs hover:bg-muted/40">
                    <span className="truncate">{s.conclusion ?? '（数据不足）'}</span>
                    <Badge variant={s.data_insufficient ? 'neutral' : 'info'}>查看依据</Badge>
                  </button>
                ))}
              </CardContent>
            </Card>
          ) : null}

          <div className="flex flex-wrap gap-2">
            {(Object.keys(MASTERY_LABELS) as MasteryLevel[]).map((lv) => (
              <Badge key={lv} variant={masteryVariant(lv)}>{MASTERY_LABELS[lv]}</Badge>
            ))}
          </div>
        </div>
      )}

      {selected ? <EvidenceDrawer snapshot={selected} onClose={() => setSelected(null)} /> : null}
      <div className="mt-6 text-[11px] text-muted-foreground">当前账号：{user?.name ?? '—'}</div>
    </WorkspaceShell>
  )
}
