import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { BarChart3, ClipboardList, MessageSquare, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { navigate } from '../../lib/router'
import { api } from '../../services/api'
import { useClassroomStore } from '../../store/classroom'
import type {
  AssessmentRecord,
  ConceptState,
  CourseLearningOverview,
  MasteryLevel,
  StudentLearningOverview,
} from '../../types/learning'
import { MASTERY_LABELS } from '../../types/learning'
import type { CourseMember, CourseSummary } from '../../types/user'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import { Field, Input } from '../ui/input'

const selectClass =
  'flex h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

function errorText(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString('zh-CN')
}

function percent(ratio: number | null): string {
  return ratio === null ? '—' : `${Math.round(ratio * 100)}%`
}

function ratioVariant(ratio: number | null): 'success' | 'warning' | 'danger' | 'outline' {
  if (ratio === null) return 'outline'
  if (ratio >= 0.8) return 'success'
  if (ratio >= 0.6) return 'warning'
  return 'danger'
}

export function LearningInsightsPanel({
  course,
  members,
  isOwner,
}: {
  course: CourseSummary
  members: CourseMember[]
  isOwner: boolean
}) {
  const [days, setDays] = useState(30)
  const [student, setStudent] = useState<StudentLearningOverview | null>(null)
  const [conceptStates, setConceptStates] = useState<ConceptState[]>([])
  const [teacher, setTeacher] = useState<CourseLearningOverview | null>(null)
  const [conceptStats, setConceptStats] = useState<Record<string, {
    levels: Record<string, number>
    evidence_count: number
    student_count: number
  }> | null>(null)
  const [coverage, setCoverage] = useState<{ enrolled: number; withEvidence: number } | null>(null)
  const [assessments, setAssessments] = useState<AssessmentRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [startingChat, setStartingChat] = useState(false)

  const [selfReport, setSelfReport] = useState({ rating: '3', comment: '' })
  const [assessmentForm, setAssessmentForm] = useState({
    type: 'quiz' as 'quiz' | 'homework',
    title: '',
    total_score: '100',
  })
  const [selectedAssessmentId, setSelectedAssessmentId] = useState('')
  const [scoreDraft, setScoreDraft] = useState<Record<string, string>>({})
  const [feedbackDraft, setFeedbackDraft] = useState<Record<string, string>>({})
  const [commonErrors, setCommonErrors] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      if (isOwner) {
        const [overview, list, statsRes, evidenceRes] = await Promise.all([
          api.courseLearningOverview(course.id, days),
          api.listAssessments(course.id),
          api.analyticsCourseConceptStats(course.id).catch(() => null),
          api.analyticsCourseEvidence(course.id).catch(() => null),
        ])
        setTeacher(overview)
        setAssessments(list.assessments)
        setConceptStats(statsRes?.concepts ?? null)
        setCoverage({
          enrolled: overview.member_count ?? 0,
          withEvidence: evidenceRes?.student_count ?? 0,
        })
      } else {
        const [overview, states] = await Promise.all([
          api.myLearningOverview({ days, course_id: course.id }),
          api.analyticsMyConceptStates(course.id).catch(() => [] as ConceptState[]),
        ])
        setStudent(overview)
        setConceptStates(states)
      }
    } catch (err) {
      setError(errorText(err, '学情加载失败'))
    } finally {
      setLoading(false)
    }
  }, [course.id, days, isOwner])

  useEffect(() => {
    void load()
  }, [load])

  const startCourseChat = async () => {
    setStartingChat(true)
    setError(null)
    try {
      await useClassroomStore
        .getState()
        .startConversation(
          ['mia'],
          isOwner ? `${course.name} · 课程学情分析` : `${course.name} · 个人学情分析`,
          course.id,
          isOwner ? '课程学情分析' : '个人学情分析',
        )
      navigate('/discussions')
    } catch (err) {
      setError(errorText(err, '课程问答创建失败'))
    } finally {
      setStartingChat(false)
    }
  }

  const submitSelfReport = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await api.submitSelfReport({
        course_id: course.id,
        rating: Number(selfReport.rating),
        comment: selfReport.comment.trim(),
      })
      setNotice('自述已记录，仅你本人和本课程教师可见')
      setSelfReport({ rating: '3', comment: '' })
      await load()
    } catch (err) {
      setError(errorText(err, '自述提交失败'))
    } finally {
      setBusy(false)
    }
  }

  const deleteMyData = async () => {
    if (!window.confirm('确定删除你在本课程的学习事件？该操作不可撤销。')) return
    setBusy(true)
    setError(null)
    try {
      const result = await api.deleteMyLearning(course.id)
      setNotice(`已删除 ${result.deleted_events} 条学习事件`)
      await load()
    } catch (err) {
      setError(errorText(err, '删除失败'))
    } finally {
      setBusy(false)
    }
  }

  const createAssessment = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await api.createAssessment(course.id, {
        type: assessmentForm.type,
        title: assessmentForm.title.trim(),
        total_score: Number(assessmentForm.total_score),
      })
      setNotice('测评已创建，可以录入成绩')
      setAssessmentForm({ type: 'quiz', title: '', total_score: '100' })
      await load()
    } catch (err) {
      setError(errorText(err, '测评创建失败'))
    } finally {
      setBusy(false)
    }
  }

  const selectAssessment = async (assessmentId: string) => {
    setSelectedAssessmentId(assessmentId)
    setScoreDraft({})
    setFeedbackDraft({})
    setCommonErrors('')
    if (!assessmentId) return
    try {
      const data = await api.assessmentResults(assessmentId)
      const scores: Record<string, string> = {}
      const feedback: Record<string, string> = {}
      for (const item of data.results) {
        scores[item.student_id] = String(item.score)
        feedback[item.student_id] = item.feedback ?? ''
      }
      setScoreDraft(scores)
      setFeedbackDraft(feedback)
    } catch (err) {
      setError(errorText(err, '已有成绩加载失败'))
    }
  }

  const saveResults = async () => {
    const assessment = assessments.find((item) => item.id === selectedAssessmentId)
    if (!assessment) return
    const errors = commonErrors
      .split(/[,，;；]/)
      .map((item) => item.trim())
      .filter(Boolean)
    const results = members
      .filter((member) => scoreDraft[member.user_id]?.trim())
      .map((member) => ({
        student_id: member.user_id,
        score: Number(scoreDraft[member.user_id]),
        max_score: assessment.total_score,
        feedback: feedbackDraft[member.user_id]?.trim() || undefined,
        detail: errors.length > 0 ? { errors } : {},
      }))
    if (results.length === 0) {
      setError('请至少填写一名学生的成绩')
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const saved = await api.submitAssessmentResults(assessment.id, results)
      setNotice(`已保存 ${saved.saved} 名学生的成绩`)
      await load()
    } catch (err) {
      setError(errorText(err, '成绩保存失败'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4" />
            学情数据
          </span>
          <span className="flex items-center gap-2">
            <select
              className={`${selectClass} w-[110px]`}
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
            >
              <option value={7}>近 7 天</option>
              <option value={30}>近 30 天</option>
              <option value={90}>近 90 天</option>
            </select>
            <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
              <RefreshCw className="h-3.5 w-3.5" />
              刷新
            </Button>
            <Button size="sm" onClick={() => void startCourseChat()} disabled={startingChat}>
              <MessageSquare className="h-3.5 w-3.5" />
              {startingChat ? '创建中…' : '课程问答'}
            </Button>
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-[11px] text-muted-foreground">
          统计由后端确定性计算；提问与反馈只代表交互行为，不代表掌握程度。无记录的指标显示“数据不足”，不做推断。
        </p>

        {error ? (
          <div className="rounded-lg border border-danger/20 bg-danger/10 px-4 py-2 text-xs text-danger">
            {error}
          </div>
        ) : null}
        {notice ? (
          <div className="rounded-lg border border-success/20 bg-success/10 px-4 py-2 text-xs text-success">
            {notice}
          </div>
        ) : null}

        {loading ? <p className="text-sm text-muted-foreground">加载中…</p> : null}

        {!loading && !isOwner && student ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                ['学习事件', student.total_events],
                ['提问', student.event_counts.question ?? 0],
                ['对话反馈', student.event_counts.feedback ?? 0],
                ['测评记录', student.assessments.length],
              ].map(([label, value]) => (
                <div key={String(label)} className="rounded-lg border border-border px-3 py-2">
                  <p className="text-[11px] text-muted-foreground">{label}</p>
                  <p className="text-lg font-semibold">{value}</p>
                </div>
              ))}
            </div>

            {student.data_insufficient ? (
              <p className="rounded-lg border border-warning/20 bg-warning/10 px-4 py-2 text-xs text-warning">
                {student.message ?? '数据不足，暂不展示统计。'}
              </p>
            ) : null}

            <section className="rounded-lg border border-border p-3">
              <h4 className="text-sm font-medium">知识点掌握地图</h4>
              <p className="mt-1 text-[11px] text-muted-foreground">
                状态来自独立作答与多次证据综合判定，不因一次错误或一次正确下结论。
              </p>
              {conceptStates.length === 0 ? (
                <p className="mt-2 text-xs text-muted-foreground">暂无足够证据形成知识点状态。</p>
              ) : (
                <ul className="mt-2 space-y-2">
                  {conceptStates.map((cs, idx) => {
                    const level = (cs.mastery_level in MASTERY_LABELS ? cs.mastery_level : 'not_assessed') as MasteryLevel
                    const reason = cs.state_reason?.why as string | undefined
                    return (
                      <li key={cs.knowledge_point_id ?? `point-${idx}`} className="rounded border border-border px-3 py-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-medium">知识点 {cs.knowledge_point_id?.slice(0, 8) ?? '未匹配'}</span>
                          <Badge variant={level === 'proficient' ? 'success' : level === 'needs_support' ? 'danger' : level === 'developing' ? 'info' : level === 'emerging' ? 'warning' : 'neutral'}>
                            {MASTERY_LABELS[level]}
                          </Badge>
                        </div>
                        <p className="mt-1 text-[11px] text-muted-foreground">
                          {reason ?? '判定依据未记录'} · {cs.evidence_count} 条证据 · 独立 {cs.independent_count} 次
                        </p>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>

            <div className="grid gap-4 lg:grid-cols-2">
              <section className="space-y-2">
                <h4 className="text-sm font-medium">反复出现的疑问</h4>
                {student.repeated_questions.length === 0 ? (
                  <p className="text-xs text-muted-foreground">数据不足：没有重复 2 次以上的提问。</p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {student.repeated_questions.map((item) => (
                      <li key={`${item.first_at}-${item.count}`} className="rounded border border-border px-3 py-2">
                        <p className="text-foreground/90">{item.question_preview}</p>
                        <p className="text-muted-foreground">
                          出现 {item.count} 次 · 最近 {formatTime(item.last_at)}
                          {item.knowledge_point ? ` · ${item.knowledge_point}` : ''}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-2">
                <h4 className="text-sm font-medium">需要复习（仅客观测评）</h4>
                {student.review_points.length === 0 ? (
                  <p className="text-xs text-muted-foreground">数据不足：暂无低于 60% 的测评记录。</p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {student.review_points.map((item) => (
                      <li
                        key={item.assessment_id}
                        className="flex items-center justify-between rounded border border-border px-3 py-2"
                      >
                        <span>{item.title}</span>
                        <span className="flex items-center gap-2">
                          {item.score}/{item.max_score}
                          <Badge variant={ratioVariant(item.ratio)}>{percent(item.ratio)}</Badge>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            <section className="space-y-2">
              <h4 className="text-sm font-medium">测验与作业表现</h4>
              {student.assessments.length === 0 ? (
                <p className="text-xs text-muted-foreground">数据不足：课程教师尚未录入你的测评成绩。</p>
              ) : (
                <div className="divide-y divide-border rounded-lg border border-border">
                  {student.assessments.map((item) => (
                    <div key={item.assessment_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
                      <span className="flex items-center gap-2">
                        <Badge variant="outline">{item.type === 'quiz' ? '测验' : '作业'}</Badge>
                        {item.title}
                      </span>
                      <span className="flex items-center gap-2 text-muted-foreground">
                        {item.score}/{item.max_score}
                        <Badge variant={ratioVariant(item.ratio)}>{percent(item.ratio)}</Badge>
                        <span>{formatTime(item.submitted_at)}</span>
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-2">
              <h4 className="text-sm font-medium">近期学习记录</h4>
              {student.recent_events.length === 0 ? (
                <p className="text-xs text-muted-foreground">数据不足：本课程还没有学习事件。</p>
              ) : (
                <ul className="space-y-1 text-xs">
                  {student.recent_events.slice(0, 5).map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border px-3 py-2">
                      <span className="flex items-center gap-2">
                        <Badge variant="outline">{item.event_label}</Badge>
                        <span className="text-foreground/90">{item.summary}</span>
                      </span>
                      <span className="text-muted-foreground">{formatTime(item.occurred_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <form className="space-y-2 rounded-lg border border-border p-3" onSubmit={submitSelfReport}>
              <h4 className="text-sm font-medium">提交学习自述</h4>
              <p className="text-[11px] text-muted-foreground">自述是主观反馈，会与客观测评分开统计。</p>
              <div className="flex flex-wrap items-end gap-3">
                <Field label="自评（1–5）">
                  <select
                    className={`${selectClass} w-[100px]`}
                    value={selfReport.rating}
                    onChange={(event) => setSelfReport((prev) => ({ ...prev, rating: event.target.value }))}
                  >
                    {[1, 2, 3, 4, 5].map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                </Field>
                <div className="min-w-[220px] flex-1">
                  <Field label="补充说明（可选）">
                    <Input
                      value={selfReport.comment}
                      maxLength={800}
                      placeholder="例如：希望多讲例题"
                      onChange={(event) => setSelfReport((prev) => ({ ...prev, comment: event.target.value }))}
                    />
                  </Field>
                </div>
                <Button type="submit" disabled={busy}>
                  提交自述
                </Button>
                <Button type="button" variant="ghost" className="text-danger" onClick={() => void deleteMyData()} disabled={busy}>
                  <Trash2 className="h-3.5 w-3.5" />
                  删除我的学习数据
                </Button>
              </div>
            </form>

            <div className="space-y-1 border-t border-border pt-3 text-[11px] text-muted-foreground">
              {Object.values(student.metric_labels).map((label) => (
                <p key={label}>{label}</p>
              ))}
              {student.limitations.map((item) => (
                <p key={item}>· {item}</p>
              ))}
            </div>
          </>
        ) : null}

        {!loading && isOwner && teacher ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                ['课程成员', teacher.member_count],
                ['活跃学生', teacher.active_student_count],
                ['学习事件', teacher.total_events],
                ['已建测评', teacher.assessments.length],
              ].map(([label, value]) => (
                <div key={String(label)} className="rounded-lg border border-border px-3 py-2">
                  <p className="text-[11px] text-muted-foreground">{label}</p>
                  <p className="text-lg font-semibold">{value}</p>
                </div>
              ))}
            </div>

            {teacher.data_insufficient ? (
              <p className="rounded-lg border border-warning/20 bg-warning/10 px-4 py-2 text-xs text-warning">
                {teacher.message ?? '数据不足，暂不展示统计。'}
              </p>
            ) : null}

            <div className="flex justify-end">
              <Button size="sm" variant="outline" onClick={() => void startCourseChat()} disabled={startingChat}>
                <MessageSquare className="mr-1 h-3.5 w-3.5" />和 Mia 讨论课程学情
              </Button>
            </div>

            {coverage ? (
              <section className="rounded-lg border border-border p-3 text-xs">
                <h4 className="text-sm font-medium">数据覆盖率</h4>
                <p className="mt-1 text-muted-foreground">
                  课程成员 {coverage.enrolled} 人 · 有足够证据可分析 {coverage.withEvidence} 人
                  {coverage.enrolled > 0
                    ? ` · 覆盖率 ${Math.round((coverage.withEvidence / coverage.enrolled) * 100)}%`
                    : ''}
                </p>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  未产生足够证据的学生不计入掌握/不掌握比例，也不被判定为学习困难。
                </p>
              </section>
            ) : null}

            <section className="rounded-lg border border-border p-3">
              <h4 className="text-sm font-medium">知识点掌握分布（基于真实证据）</h4>
              <p className="mt-1 text-[11px] text-muted-foreground">每行一个知识点，按五值状态统计人数；证据不足者单列不计入比例。</p>
              {!conceptStats || Object.keys(conceptStats).length === 0 ? (
                <p className="mt-2 text-xs text-muted-foreground">暂无足够证据形成知识点状态分布。</p>
              ) : (
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-border text-left text-muted-foreground">
                        <th className="py-1.5 pr-3">知识点</th>
                        <th className="py-1.5 pr-3">掌握较好</th>
                        <th className="py-1.5 pr-3">正在形成</th>
                        <th className="py-1.5 pr-3">初步接触</th>
                        <th className="py-1.5 pr-3">需要支持</th>
                        <th className="py-1.5 pr-3">暂无法判断</th>
                        <th className="py-1.5">证据</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(conceptStats).map(([pid, s]) => (
                        <tr key={pid} className="border-b border-border/60">
                          <td className="py-1.5 pr-3 font-mono">{pid.slice(0, 10)}</td>
                          <td className="py-1.5 pr-3">{s.levels?.proficient ?? 0}</td>
                          <td className="py-1.5 pr-3">{s.levels?.developing ?? 0}</td>
                          <td className="py-1.5 pr-3">{s.levels?.emerging ?? 0}</td>
                          <td className="py-1.5 pr-3">{s.levels?.needs_support ?? 0}</td>
                          <td className="py-1.5 pr-3">{s.levels?.not_assessed ?? 0}</td>
                          <td className="py-1.5">{s.evidence_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <div className="grid gap-4 lg:grid-cols-2">
              <section className="space-y-2">
                <h4 className="text-sm font-medium">知识点提问分布</h4>
                {teacher.knowledge_point_distribution.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    数据不足：暂无按知识点匹配到的提问（未匹配 {teacher.unlabeled_question_count} 条）。
                  </p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {teacher.knowledge_point_distribution.map((item) => (
                      <li key={item.knowledge_point_id} className="flex items-center justify-between rounded border border-border px-3 py-2">
                        <span>{item.name ?? '未命名知识点'}</span>
                        <span className="text-muted-foreground">
                          {item.question_count} 次提问 · {item.student_count} 名学生
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-2">
                <h4 className="text-sm font-medium">客观测评（教师录入）</h4>
                {teacher.assessments.length === 0 ? (
                  <p className="text-xs text-muted-foreground">数据不足：还没有创建测评。</p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {teacher.assessments.map((item) => (
                      <li key={item.assessment_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border px-3 py-2">
                        <span className="flex items-center gap-2">
                          <Badge variant="outline">{item.type === 'quiz' ? '测验' : '作业'}</Badge>
                          {item.title}
                        </span>
                        <span className="flex items-center gap-2 text-muted-foreground">
                          {item.submitted_count}/{item.member_count} 人
                          <Badge variant={ratioVariant(item.avg_ratio)}>{percent(item.avg_ratio)}</Badge>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-2">
                <h4 className="text-sm font-medium">常见错误</h4>
                {teacher.common_errors.length === 0 ? (
                  <p className="text-xs text-muted-foreground">数据不足：录入成绩时可填写共性问题，才会产生统计。</p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {teacher.common_errors.map((item) => (
                      <li key={item.error} className="flex items-center justify-between rounded border border-border px-3 py-2">
                        <span>{item.error}</span>
                        <Badge variant="outline">{item.count} 次</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="space-y-2">
                <h4 className="text-sm font-medium">薄弱知识点（仅客观测评）</h4>
                {teacher.weak_knowledge_points.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    数据不足：需要教师在录入成绩时按知识点拆分得分（API detail.knowledge_points）。
                  </p>
                ) : (
                  <ul className="space-y-1 text-xs">
                    {teacher.weak_knowledge_points.map((item) => (
                      <li key={item.name} className="flex items-center justify-between rounded border border-border px-3 py-2">
                        <span>{item.name}</span>
                        <span className="text-muted-foreground">
                          {item.student_count} 人 · {item.attempts} 次
                          <Badge className="ml-2" variant={ratioVariant(item.avg_ratio)}>
                            {percent(item.avg_ratio)}
                          </Badge>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            <section className="space-y-2">
              <h4 className="text-sm font-medium">学生反馈与自述</h4>
              <p className="text-xs text-muted-foreground">
                对话反馈：有帮助 {teacher.feedback.rating_counts.up} · 中立 {teacher.feedback.rating_counts.neutral} · 没帮助{' '}
                {teacher.feedback.rating_counts.down}
              </p>
              {teacher.feedback.self_reports.length === 0 ? (
                <p className="text-xs text-muted-foreground">数据不足：学生尚未提交自述。</p>
              ) : (
                <ul className="space-y-1 text-xs">
                  {teacher.feedback.self_reports.map((item) => (
                    <li key={`${item.occurred_at}-${item.rating}`} className="rounded border border-border px-3 py-2">
                      <span className="text-muted-foreground">自评 {item.rating ?? '—'}/5 · {formatTime(item.occurred_at)}</span>
                      <p className="text-foreground/90">{item.comment ?? '（无补充说明）'}</p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="space-y-2">
              <h4 className="text-sm font-medium">近期趋势（按天）</h4>
              {teacher.trend.length === 0 ? (
                <p className="text-xs text-muted-foreground">数据不足：统计窗口内没有活动。</p>
              ) : (
                <div className="flex flex-wrap gap-2 text-[11px]">
                  {teacher.trend.slice(-10).map((item) => (
                    <span key={item.date} className="rounded border border-border px-2 py-1 text-muted-foreground">
                      {item.date} · {item.events} 事件 · {item.active_students} 人
                      {item.avg_assessment_ratio !== null ? ` · 测评 ${percent(item.avg_assessment_ratio)}` : ''}
                    </span>
                  ))}
                </div>
              )}
            </section>

            <form className="space-y-2 rounded-lg border border-border p-3" onSubmit={createAssessment}>
              <h4 className="flex items-center gap-2 text-sm font-medium">
                <Plus className="h-4 w-4" />
                创建测验/作业（仅记录结果）
              </h4>
              <div className="flex flex-wrap items-end gap-3">
                <Field label="类型">
                  <select
                    className={`${selectClass} w-[110px]`}
                    value={assessmentForm.type}
                    onChange={(event) =>
                      setAssessmentForm((prev) => ({ ...prev, type: event.target.value as 'quiz' | 'homework' }))
                    }
                  >
                    <option value="quiz">测验</option>
                    <option value="homework">作业</option>
                  </select>
                </Field>
                <div className="min-w-[200px] flex-1">
                  <Field label="标题">
                    <Input
                      required
                      maxLength={200}
                      value={assessmentForm.title}
                      placeholder="例如：第三章随堂测验"
                      onChange={(event) => setAssessmentForm((prev) => ({ ...prev, title: event.target.value }))}
                    />
                  </Field>
                </div>
                <Field label="满分">
                  <Input
                    type="number"
                    min={1}
                    max={1000}
                    className="w-[100px]"
                    value={assessmentForm.total_score}
                    onChange={(event) => setAssessmentForm((prev) => ({ ...prev, total_score: event.target.value }))}
                  />
                </Field>
                <Button type="submit" disabled={busy}>
                  创建
                </Button>
              </div>
            </form>

            <section className="space-y-2 rounded-lg border border-border p-3">
              <h4 className="flex items-center gap-2 text-sm font-medium">
                <ClipboardList className="h-4 w-4" />
                录入成绩
              </h4>
              <select
                className={selectClass}
                value={selectedAssessmentId}
                onChange={(event) => void selectAssessment(event.target.value)}
              >
                <option value="">选择测评…</option>
                {assessments.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}（{item.type === 'quiz' ? '测验' : '作业'}）
                  </option>
                ))}
              </select>
              {selectedAssessmentId ? (
                <>
                  <Field label="本次共性问题（逗号分隔，写入常见错误统计）">
                    <Input
                      value={commonErrors}
                      placeholder="例如：混淆沉没成本, 忽略机会成本"
                      onChange={(event) => setCommonErrors(event.target.value)}
                    />
                  </Field>
                  <div className="divide-y divide-border rounded-lg border border-border">
                    {members.map((member) => (
                      <div key={member.user_id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
                        <span className="min-w-[120px] flex-1">{member.name}</span>
                        <Input
                          type="number"
                          min={0}
                          className="w-[90px]"
                          placeholder="得分"
                          value={scoreDraft[member.user_id] ?? ''}
                          onChange={(event) =>
                            setScoreDraft((prev) => ({ ...prev, [member.user_id]: event.target.value }))
                          }
                        />
                        <Input
                          className="min-w-[160px] flex-1"
                          placeholder="反馈（可选）"
                          value={feedbackDraft[member.user_id] ?? ''}
                          onChange={(event) =>
                            setFeedbackDraft((prev) => ({ ...prev, [member.user_id]: event.target.value }))
                          }
                        />
                      </div>
                    ))}
                  </div>
                  <div className="flex justify-end">
                    <Button onClick={() => void saveResults()} disabled={busy}>
                      保存成绩
                    </Button>
                  </div>
                </>
              ) : null}
            </section>

            <div className="space-y-1 border-t border-border pt-3 text-[11px] text-muted-foreground">
              {Object.values(teacher.sources).map((item) => (
                <p key={item.label}>
                  {item.label}（
                  {'available' in item ? (item.available ? '有数据' : '暂无数据') : '未启用'}）
                </p>
              ))}
              {teacher.limitations.map((item) => (
                <p key={item}>· {item}</p>
              ))}
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  )
}
