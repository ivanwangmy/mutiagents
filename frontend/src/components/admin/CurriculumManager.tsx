import { useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Download,
  FileUp,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from '../ui/dialog'
import { Field, Input, Textarea } from '../ui/input'
import { api } from '../../services/api'
import {
  CATEGORY_LABELS,
  CATEGORY_ORDER,
  FIELD_LABELS,
  PARSE_STATUS_LABELS,
  VERSION_STATUS_LABELS,
  type AdminMajor,
  type AdminSchool,
  type CurriculumCourseItem,
  type CurriculumVersionDetail,
  type CurriculumVersionSummary,
} from '../../types/curriculum'

const CATEGORY_OPTIONS = CATEGORY_ORDER.filter((item) => item !== 'unclassified')

function errorText(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback
}

function statusVariant(status: string): 'default' | 'outline' | 'success' | 'warning' | 'danger' {
  if (status === 'published') return 'success'
  if (status === 'pending_review') return 'warning'
  if (status === 'archived') return 'outline'
  return 'default'
}

function toNumberOrNull(value: string): number | null {
  const text = value.trim()
  if (!text) return null
  const parsed = Number(text)
  return Number.isFinite(parsed) ? parsed : null
}

interface CourseFormState {
  name: string
  category: string
  course_code: string
  credits: string
  total_hours: string
  theory_hours: string
  lab_hours: string
  computer_hours: string
  practice_hours: string
  suggested_term: string
  description: string
}

const EMPTY_COURSE: CourseFormState = {
  name: '',
  category: 'public_basic',
  course_code: '',
  credits: '',
  total_hours: '',
  theory_hours: '',
  lab_hours: '',
  computer_hours: '',
  practice_hours: '',
  suggested_term: '',
  description: '',
}

export function CurriculumManager() {
  const [school, setSchool] = useState<AdminSchool | null>(null)
  const [majors, setMajors] = useState<AdminMajor[]>([])
  const [majorId, setMajorId] = useState('')
  const [versions, setVersions] = useState<CurriculumVersionSummary[]>([])
  const [versionId, setVersionId] = useState('')
  const [detail, setDetail] = useState<CurriculumVersionDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [majorOpen, setMajorOpen] = useState(false)
  const [majorForm, setMajorForm] = useState({
    name: '',
    collegeName: '',
    degree: '',
    durationYears: '4',
  })
  const [versionOpen, setVersionOpen] = useState(false)
  const [versionForm, setVersionForm] = useState({
    versionCode: '',
    title: '',
    degree: '',
    durationYears: '4',
    totalCredits: '',
  })
  const [metaOpen, setMetaOpen] = useState(false)
  const [metaForm, setMetaForm] = useState({
    title: '',
    degree: '',
    durationYears: '',
    totalCredits: '',
    objectives: '',
    graduationRequirements: '',
  })
  const [courseOpen, setCourseOpen] = useState(false)
  const [editingCourse, setEditingCourse] = useState<CurriculumCourseItem | null>(null)
  const [courseForm, setCourseForm] = useState<CourseFormState>(EMPTY_COURSE)
  const [prereqCourse, setPrereqCourse] = useState<CurriculumCourseItem | null>(null)
  const [prereqId, setPrereqId] = useState('')

  const editable = detail !== null && ['draft', 'pending_review'].includes(detail.status)

  const loadMajors = async () => {
    const list = await api.adminMajors()
    setMajors(list)
    if (!majorId && list.length > 0) {
      setMajorId(list[0].id)
    } else if (majorId && !list.some((item) => item.id === majorId)) {
      setMajorId(list[0]?.id ?? '')
    }
    return list
  }

  const loadVersions = async (targetMajorId: string) => {
    if (!targetMajorId) {
      setVersions([])
      setVersionId('')
      return
    }
    const list = await api.adminVersions(targetMajorId)
    setVersions(list)
    setVersionId((current) => {
      if (current && list.some((item) => item.id === current)) return current
      return list[0]?.id ?? ''
    })
  }

  const refreshAll = async (targetVersionId?: string) => {
    await Promise.all([loadMajors(), loadVersions(majorId)])
    const target = targetVersionId ?? versionId
    if (target) {
      setDetail(await api.adminVersion(target))
    }
  }

  useEffect(() => {
    const bootstrap = async () => {
      try {
        const [schoolInfo, majorList] = await Promise.all([
          api.adminSchool(),
          api.adminMajors(),
        ])
        setSchool(schoolInfo)
        setMajors(majorList)
        if (majorList.length > 0) setMajorId(majorList[0].id)
        setError(null)
      } catch (err) {
        setError(errorText(err, '培养方案数据加载失败'))
      } finally {
        setLoading(false)
      }
    }
    void bootstrap()
  }, [])

  useEffect(() => {
    if (!majorId) return
    const run = async () => {
      try {
        await loadVersions(majorId)
      } catch (err) {
        setError(errorText(err, '版本列表加载失败'))
      }
    }
    void run()
  }, [majorId])

  useEffect(() => {
    if (!versionId) {
      setDetail(null)
      return
    }
    const run = async () => {
      try {
        setDetail(await api.adminVersion(versionId))
        setError(null)
      } catch (err) {
        setError(errorText(err, '培养方案详情加载失败'))
      }
    }
    void run()
  }, [versionId])

  const selectedMajor = useMemo(
    () => majors.find((item) => item.id === majorId) ?? null,
    [majors, majorId],
  )

  const runAction = async (action: () => Promise<void>, success?: string) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await action()
      if (success) setNotice(success)
    } catch (err) {
      setError(errorText(err, '操作失败'))
    } finally {
      setBusy(false)
    }
  }

  const createMajor = async (event: FormEvent) => {
    event.preventDefault()
    await runAction(async () => {
      const created = await api.createMajor({
        name: majorForm.name.trim(),
        college_id: school?.colleges[0]?.id,
        college_name: majorForm.collegeName.trim() || undefined,
        degree: majorForm.degree.trim() || undefined,
        duration_years: toNumberOrNull(majorForm.durationYears) ?? undefined,
      })
      setMajorOpen(false)
      setMajorForm({ name: '', collegeName: '', degree: '', durationYears: '4' })
      await refreshAll()
      setMajorId(created.id)
    }, '专业已创建')
  }

  const createVersion = async (event: FormEvent) => {
    event.preventDefault()
    await runAction(async () => {
      const created = await api.createVersion(majorId, {
        version_code: versionForm.versionCode.trim(),
        title: versionForm.title.trim(),
        degree: versionForm.degree.trim() || undefined,
        duration_years: toNumberOrNull(versionForm.durationYears) ?? undefined,
        total_credits: toNumberOrNull(versionForm.totalCredits) ?? undefined,
      })
      setVersionOpen(false)
      setVersionForm({
        versionCode: '',
        title: '',
        degree: '',
        durationYears: '4',
        totalCredits: '',
      })
      await loadVersions(majorId)
      setVersionId(created.id)
    }, '版本已创建，请上传原件')
  }

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || !detail) return
    await runAction(async () => {
      const updated = await api.uploadVersionFile(detail.id, file)
      setDetail(updated)
      await loadVersions(majorId)
      await loadMajors()
    }, '原件已上传并完成解析，请逐门确认课程')
  }

  const reparse = async () => {
    if (!detail) return
    await runAction(async () => {
      const updated = await api.reparseVersion(detail.id)
      setDetail(updated)
      await loadVersions(majorId)
    }, '已重新解析')
  }

  const publish = async () => {
    if (!detail) return
    if (!window.confirm('发布后该版本将不可修改，教师可据此建课，确认发布？')) return
    await runAction(async () => {
      const updated = await api.publishVersion(detail.id)
      setDetail(updated)
      await refreshAll(detail.id)
    }, '培养方案已发布')
  }

  const confirmAll = async () => {
    if (!detail) return
    if (!window.confirm('将全部课程标记为“已确认”，请确认已逐门核对原件。')) return
    await runAction(async () => {
      const updated = await api.confirmAllCourses(detail.id)
      setDetail(updated)
    }, '全部课程已确认')
  }

  const archive = async () => {
    if (!detail) return
    if (!window.confirm('归档后该版本不再出现在列表中，历史原件仍保留，确认归档？')) return
    await runAction(async () => {
      await api.archiveVersion(detail.id)
      setVersionId('')
      setDetail(null)
      await refreshAll()
    }, '版本已归档')
  }

  const openMeta = () => {
    if (!detail) return
    setMetaForm({
      title: detail.title,
      degree: detail.degree ?? '',
      durationYears: detail.duration_years ? String(detail.duration_years) : '',
      totalCredits: detail.total_credits !== null ? String(detail.total_credits) : '',
      objectives: detail.objectives ?? '',
      graduationRequirements: detail.graduation_requirements ?? '',
    })
    setMetaOpen(true)
  }

  const saveMeta = async (event: FormEvent) => {
    event.preventDefault()
    if (!detail) return
    await runAction(async () => {
      const updated = await api.updateVersion(detail.id, {
        title: metaForm.title.trim(),
        degree: metaForm.degree.trim() || undefined,
        duration_years: toNumberOrNull(metaForm.durationYears) ?? undefined,
        total_credits: toNumberOrNull(metaForm.totalCredits),
        objectives: metaForm.objectives,
        graduation_requirements: metaForm.graduationRequirements,
      })
      setDetail(updated)
      setMetaOpen(false)
      await loadVersions(majorId)
    }, '方案信息已保存')
  }

  const openCreateCourse = () => {
    setEditingCourse(null)
    setCourseForm(EMPTY_COURSE)
    setCourseOpen(true)
  }

  const openEditCourse = (course: CurriculumCourseItem) => {
    setEditingCourse(course)
    setCourseForm({
      name: course.name,
      category: course.category,
      course_code: course.course_code ?? '',
      credits: course.credits !== null ? String(course.credits) : '',
      total_hours: course.total_hours !== null ? String(course.total_hours) : '',
      theory_hours: course.theory_hours !== null ? String(course.theory_hours) : '',
      lab_hours: course.lab_hours !== null ? String(course.lab_hours) : '',
      computer_hours: course.computer_hours !== null ? String(course.computer_hours) : '',
      practice_hours: course.practice_hours !== null ? String(course.practice_hours) : '',
      suggested_term: course.suggested_term ?? '',
      description: course.description ?? '',
    })
    setCourseOpen(true)
  }

  const saveCourse = async (event: FormEvent) => {
    event.preventDefault()
    if (!detail) return
    await runAction(async () => {
      if (editingCourse) {
        await api.updateCurriculumCourse(editingCourse.id, {
          name: courseForm.name.trim(),
          category: courseForm.category,
          course_code: courseForm.course_code.trim() || null,
          credits: toNumberOrNull(courseForm.credits),
          total_hours: toNumberOrNull(courseForm.total_hours),
          theory_hours: toNumberOrNull(courseForm.theory_hours),
          lab_hours: toNumberOrNull(courseForm.lab_hours),
          computer_hours: toNumberOrNull(courseForm.computer_hours),
          practice_hours: toNumberOrNull(courseForm.practice_hours),
          suggested_term: courseForm.suggested_term.trim() || null,
          description: courseForm.description.trim() || null,
        })
      } else {
        await api.createCurriculumCourse(detail.id, {
          name: courseForm.name.trim(),
          category: courseForm.category,
          course_code: courseForm.course_code.trim() || undefined,
          credits: toNumberOrNull(courseForm.credits),
          total_hours: toNumberOrNull(courseForm.total_hours),
          theory_hours: toNumberOrNull(courseForm.theory_hours),
          lab_hours: toNumberOrNull(courseForm.lab_hours),
          computer_hours: toNumberOrNull(courseForm.computer_hours),
          practice_hours: toNumberOrNull(courseForm.practice_hours),
          suggested_term: courseForm.suggested_term.trim() || undefined,
          description: courseForm.description.trim() || undefined,
        })
      }
      setCourseOpen(false)
      setDetail(await api.adminVersion(detail.id))
      await loadVersions(majorId)
    }, editingCourse ? '课程已更新' : '课程已新增并确认')
  }

  const confirmCourse = async (course: CurriculumCourseItem) => {
    await runAction(async () => {
      await api.updateCurriculumCourse(course.id, { status: 'confirmed' })
      if (detail) setDetail(await api.adminVersion(detail.id))
      await loadVersions(majorId)
    }, `已确认「${course.name}」`)
  }

  const deleteCourse = async (course: CurriculumCourseItem) => {
    if (!detail) return
    if (!window.confirm(`确认删除课程「${course.name}」？`)) return
    await runAction(async () => {
      await api.deleteCurriculumCourse(course.id)
      setDetail(await api.adminVersion(detail.id))
      await loadVersions(majorId)
    }, '课程已删除')
  }

  const addPrerequisite = async (event: FormEvent) => {
    event.preventDefault()
    if (!prereqCourse || !prereqId || !detail) return
    await runAction(async () => {
      const updated = await api.addPrerequisite(prereqCourse.id, {
        prerequisite_course_id: prereqId,
      })
      setDetail(updated)
      setPrereqCourse(null)
      setPrereqId('')
    }, '先修关系已建立')
  }

  const removePrerequisite = async (prerequisiteId: string) => {
    if (!detail) return
    await runAction(async () => {
      setDetail(await api.deletePrerequisite(prerequisiteId))
    }, '先修关系已删除')
  }

  if (loading) {
    return <p className="text-sm text-muted-foreground">正在加载培养方案数据…</p>
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[250px_1fr]">
      <div className="space-y-4">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle>学校与专业</CardTitle>
            <Button size="sm" variant="outline" onClick={() => setMajorOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              专业
            </Button>
          </CardHeader>
          <CardContent className="px-3 pb-3 pt-0">
            <p className="px-2 pb-2 text-xs text-muted-foreground">
              {school?.name ?? '未获取学校'}
              {school?.city ? ` · ${school.city}` : ''}
            </p>
            <div className="space-y-1">
              {majors.length === 0 ? (
                <p className="px-2 py-3 text-xs text-muted-foreground">还没有专业，请先创建</p>
              ) : (
                majors.map((major) => (
                  <button
                    key={major.id}
                    type="button"
                    onClick={() => setMajorId(major.id)}
                    className={`w-full rounded-lg px-2.5 py-2 text-left transition-colors ${
                      major.id === majorId ? 'bg-muted' : 'hover:bg-muted/60'
                    }`}
                  >
                    <p className="text-sm font-medium">{major.name}</p>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {major.college_name} · {major.version_count} 个版本
                      {major.published_count > 0 ? ` · ${major.published_count} 个已发布` : ''}
                    </p>
                  </button>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle>版本与历史</CardTitle>
            <Button
              size="sm"
              variant="outline"
              disabled={!majorId}
              onClick={() => {
                setVersionForm((prev) => ({
                  ...prev,
                  degree: selectedMajor?.degree ?? '',
                  durationYears: selectedMajor?.duration_years
                    ? String(selectedMajor.duration_years)
                    : '4',
                }))
                setVersionOpen(true)
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              版本
            </Button>
          </CardHeader>
          <CardContent className="px-3 pb-3 pt-0">
            <div className="space-y-1">
              {versions.length === 0 ? (
                <p className="px-2 py-3 text-xs text-muted-foreground">
                  还没有培养方案版本
                </p>
              ) : (
                versions.map((version) => (
                  <button
                    key={version.id}
                    type="button"
                    onClick={() => setVersionId(version.id)}
                    className={`w-full rounded-lg px-2.5 py-2 text-left transition-colors ${
                      version.id === versionId ? 'bg-muted' : 'hover:bg-muted/60'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-medium">
                        {version.version_code} 版
                      </p>
                      <Badge variant={statusVariant(version.status)}>
                        {VERSION_STATUS_LABELS[version.status] ?? version.status}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {version.course_count} 门课程 · 已确认 {version.confirmed_count}
                    </p>
                  </button>
                ))
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="min-w-0 space-y-4">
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

        {!detail ? (
          <Card>
            <CardContent className="py-10 text-center text-sm text-muted-foreground">
              请选择一个培养方案版本；没有版本时先创建版本并上传原件
            </CardContent>
          </Card>
        ) : (
          <>
            <Card>
              <CardHeader className="gap-2 pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle className="text-base">{detail.title}</CardTitle>
                  <Badge variant={statusVariant(detail.status)}>
                    {VERSION_STATUS_LABELS[detail.status] ?? detail.status}
                  </Badge>
                  <Badge
                    variant={
                      detail.parse_status === 'failed'
                        ? 'danger'
                        : detail.parse_status === 'parsed'
                          ? 'success'
                          : 'outline'
                    }
                  >
                    {PARSE_STATUS_LABELS[detail.parse_status] ?? detail.parse_status}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  {detail.major_name} · {detail.version_code} 版
                  {detail.total_credits !== null ? ` · 总学分 ${detail.total_credits}` : ''}
                  {detail.duration_years ? ` · 学制 ${detail.duration_years} 年` : ''}
                  {detail.degree ? ` · ${detail.degree}` : ''}
                  {detail.published_at
                    ? ` · 发布于 ${new Date(detail.published_at).toLocaleString()}`
                    : ''}
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".pdf,.docx,.xlsx"
                    className="hidden"
                    onChange={handleFile}
                  />
                  <Button
                    size="sm"
                    disabled={!editable || busy}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <FileUp className="h-3.5 w-3.5" />
                    {detail.source_file ? '重新上传原件' : '上传原件'}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!editable || !detail.source_file || busy}
                    onClick={() => void reparse()}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    重新解析
                  </Button>
                  <Button size="sm" variant="outline" onClick={openMeta} disabled={!editable || busy}>
                    <Pencil className="h-3.5 w-3.5" />
                    编辑方案信息
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!editable || busy}
                    onClick={() => void confirmAll()}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    确认全部课程
                  </Button>
                  <Button
                    size="sm"
                    disabled={!editable || busy}
                    onClick={() => void publish()}
                  >
                    发布版本
                  </Button>
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={detail.status === 'published' || busy}
                    onClick={() => void archive()}
                  >
                    归档
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 pt-0">
                {detail.source_file ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs">
                    <span className="min-w-0 truncate">
                      原件：{detail.source_file.original_name}（
                      {Math.max(1, Math.round(detail.source_file.size_bytes / 1024))} KB）
                    </span>
                    <a
                      className="inline-flex items-center gap-1 text-primary hover:underline"
                      href={api.curriculumFileUrl(detail.source_file.id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Download className="h-3.5 w-3.5" />
                      下载原件
                    </a>
                  </div>
                ) : (
                  <p className="rounded-lg border border-dashed border-border px-3 py-2 text-xs text-muted-foreground">
                    尚未上传培养方案原件。解析结果必须人工审核后才能发布。
                  </p>
                )}
                {detail.parse_error ? (
                  <p className="rounded-lg border border-danger/20 bg-danger/10 px-3 py-2 text-xs text-danger">
                    解析失败：{detail.parse_error}
                  </p>
                ) : null}
                {detail.parse_warnings.length > 0 ? (
                  <div className="rounded-lg border border-warning/20 bg-warning/10 px-3 py-2 text-xs text-warning">
                    <p className="font-medium">解析提示</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {detail.parse_warnings.map((warning, index) => (
                        <li key={`${warning}-${index}`}>{warning}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle>培养目标与毕业要求</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3 pt-0 md:grid-cols-2">
                <div>
                  <p className="mb-1 text-xs font-medium text-muted-foreground">培养目标</p>
                  <p className="whitespace-pre-wrap text-sm leading-6">
                    {detail.objectives || '待填写'}
                  </p>
                </div>
                <div>
                  <p className="mb-1 text-xs font-medium text-muted-foreground">毕业要求</p>
                  <p className="whitespace-pre-wrap text-sm leading-6">
                    {detail.graduation_requirements || '待填写'}
                  </p>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle>
                  课程体系（{detail.courses.length} 门）
                  {detail.courses.length > 0
                    ? ` · 已确认 ${detail.courses.filter((item) => item.status === 'confirmed').length}`
                    : ''}
                </CardTitle>
                <Button size="sm" variant="outline" disabled={!editable} onClick={openCreateCourse}>
                  <Plus className="h-3.5 w-3.5" />
                  新增课程
                </Button>
              </CardHeader>
              <CardContent className="space-y-5 pt-0">
                {detail.courses.length === 0 ? (
                  <p className="py-6 text-center text-sm text-muted-foreground">
                    暂无课程，请上传原件解析或手工新增
                  </p>
                ) : (
                  CATEGORY_ORDER.map((category) => {
                    const items = detail.courses.filter(
                      (course) => course.category === category,
                    )
                    if (items.length === 0) return null
                    return (
                      <div key={category}>
                        <div className="mb-2 flex items-center gap-2">
                          <BookOpen className="h-3.5 w-3.5 text-muted-foreground" />
                          <h4 className="text-sm font-semibold">
                            {detail.category_labels[category] ??
                              CATEGORY_LABELS[category] ??
                              category}
                          </h4>
                          <span className="text-xs text-muted-foreground">
                            {items.length} 门
                          </span>
                        </div>
                        <div className="overflow-x-auto rounded-lg border border-border">
                          <table className="w-full min-w-[760px] text-left text-xs">
                            <thead className="bg-muted/60 text-muted-foreground">
                              <tr>
                                <th className="px-3 py-2 font-medium">课程</th>
                                <th className="px-3 py-2 font-medium">学分</th>
                                <th className="px-3 py-2 font-medium">学时</th>
                                <th className="px-3 py-2 font-medium">学期</th>
                                <th className="px-3 py-2 font-medium">先修课程</th>
                                <th className="px-3 py-2 font-medium">状态</th>
                                <th className="px-3 py-2 text-right font-medium">操作</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                              {items.map((course) => (
                                <tr key={course.id} className="align-top">
                                  <td className="px-3 py-2">
                                    <p className="font-medium text-foreground">{course.name}</p>
                                    {course.course_code ? (
                                      <p className="text-[11px] text-muted-foreground">
                                        {course.course_code}
                                      </p>
                                    ) : null}
                                    {course.uncertain_fields.length > 0 ? (
                                      <div className="mt-1 flex flex-wrap gap-1">
                                        {course.uncertain_fields.map((field) => (
                                          <Badge key={field} variant="warning">
                                            {FIELD_LABELS[field] ?? field} 待确认
                                          </Badge>
                                        ))}
                                      </div>
                                    ) : null}
                                  </td>
                                  <td className="px-3 py-2">{course.credits ?? '—'}</td>
                                  <td className="px-3 py-2">
                                    <p>{course.total_hours ?? '—'} 总</p>
                                    <p className="text-[11px] text-muted-foreground">
                                      理 {course.theory_hours ?? '—'} · 实{' '}
                                      {course.lab_hours ?? '—'} · 机{' '}
                                      {course.computer_hours ?? '—'} · 践{' '}
                                      {course.practice_hours ?? '—'}
                                    </p>
                                  </td>
                                  <td className="px-3 py-2">{course.suggested_term ?? '—'}</td>
                                  <td className="px-3 py-2">
                                    <div className="flex flex-wrap gap-1">
                                      {course.prerequisites.length === 0 ? (
                                        <span className="text-muted-foreground">—</span>
                                      ) : (
                                        course.prerequisites.map((item) => (
                                          <span
                                            key={item.id}
                                            className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5"
                                          >
                                            {item.prerequisite_name}
                                            <span className="text-[10px] text-muted-foreground">
                                              {item.source === 'parsed' ? '原件' : '人工'}
                                            </span>
                                            {editable ? (
                                              <button
                                                type="button"
                                                className="text-muted-foreground hover:text-danger"
                                                onClick={() => void removePrerequisite(item.id)}
                                                title="删除先修关系"
                                              >
                                                ×
                                              </button>
                                            ) : null}
                                          </span>
                                        ))
                                      )}
                                      {editable ? (
                                        <button
                                          type="button"
                                          className="text-[11px] text-primary hover:underline"
                                          onClick={() => {
                                            setPrereqCourse(course)
                                            setPrereqId('')
                                          }}
                                        >
                                          + 先修
                                        </button>
                                      ) : null}
                                    </div>
                                  </td>
                                  <td className="px-3 py-2">
                                    <Badge
                                      variant={
                                        course.status === 'confirmed' ? 'success' : 'warning'
                                      }
                                    >
                                      {course.status === 'confirmed'
                                        ? '已确认'
                                        : course.status === 'parsed'
                                          ? '待审核'
                                          : '待确认'}
                                    </Badge>
                                  </td>
                                  <td className="px-3 py-2">
                                    <div className="flex justify-end gap-1">
                                      <Button
                                        size="sm"
                                        variant="ghost"
                                        disabled={!editable}
                                        onClick={() => openEditCourse(course)}
                                        title="编辑课程"
                                      >
                                        <Pencil className="h-3.5 w-3.5" />
                                      </Button>
                                      {course.status !== 'confirmed' ? (
                                        <Button
                                          size="sm"
                                          variant="ghost"
                                          disabled={!editable}
                                          onClick={() => void confirmCourse(course)}
                                          title="确认课程"
                                        >
                                          <CheckCircle2 className="h-3.5 w-3.5" />
                                        </Button>
                                      ) : null}
                                      <Button
                                        size="sm"
                                        variant="ghost"
                                        disabled={!editable}
                                        onClick={() => void deleteCourse(course)}
                                        title="删除课程"
                                      >
                                        <Trash2 className="h-3.5 w-3.5 text-danger" />
                                      </Button>
                                    </div>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )
                  })
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>

      <Dialog open={majorOpen} onOpenChange={setMajorOpen}>
        <DialogContent className="left-1/2 top-1/2 w-[min(460px,92vw)] -translate-x-1/2 -translate-y-1/2 rounded-xl p-5">
          <DialogTitle>新增专业</DialogTitle>
          <DialogDescription>第一阶段只用一所学校，专业挂在学校下。</DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void createMajor(event)}>
            <Field label="专业名称">
              <Input
                required
                value={majorForm.name}
                onChange={(event) =>
                  setMajorForm((prev) => ({ ...prev, name: event.target.value }))
                }
              />
            </Field>
            <Field label="学院" hint={`留空时使用：${school?.colleges[0]?.name ?? '暂无可选学院'}`}>
              <Input
                value={majorForm.collegeName}
                onChange={(event) =>
                  setMajorForm((prev) => ({ ...prev, collegeName: event.target.value }))
                }
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="授予学位">
                <Input
                  value={majorForm.degree}
                  onChange={(event) =>
                    setMajorForm((prev) => ({ ...prev, degree: event.target.value }))
                  }
                />
              </Field>
              <Field label="学制（年）">
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={majorForm.durationYears}
                  onChange={(event) =>
                    setMajorForm((prev) => ({ ...prev, durationYears: event.target.value }))
                  }
                />
              </Field>
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setMajorOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={busy}>
                创建
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={versionOpen} onOpenChange={setVersionOpen}>
        <DialogContent className="left-1/2 top-1/2 w-[min(460px,92vw)] -translate-x-1/2 -translate-y-1/2 rounded-xl p-5">
          <DialogTitle>新建培养方案版本</DialogTitle>
          <DialogDescription>版本号用于区分不同年级，发布后作为历史版本保留。</DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void createVersion(event)}>
            <div className="grid grid-cols-2 gap-3">
              <Field label="版本号">
                <Input
                  required
                  placeholder="2024"
                  value={versionForm.versionCode}
                  onChange={(event) =>
                    setVersionForm((prev) => ({ ...prev, versionCode: event.target.value }))
                  }
                />
              </Field>
              <Field label="总学分">
                <Input
                  type="number"
                  step="0.5"
                  value={versionForm.totalCredits}
                  onChange={(event) =>
                    setVersionForm((prev) => ({ ...prev, totalCredits: event.target.value }))
                  }
                />
              </Field>
            </div>
            <Field label="方案名称">
              <Input
                required
                placeholder="2024 版本科培养方案"
                value={versionForm.title}
                onChange={(event) =>
                  setVersionForm((prev) => ({ ...prev, title: event.target.value }))
                }
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="授予学位">
                <Input
                  value={versionForm.degree}
                  onChange={(event) =>
                    setVersionForm((prev) => ({ ...prev, degree: event.target.value }))
                  }
                />
              </Field>
              <Field label="学制（年）">
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={versionForm.durationYears}
                  onChange={(event) =>
                    setVersionForm((prev) => ({ ...prev, durationYears: event.target.value }))
                  }
                />
              </Field>
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setVersionOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={busy}>
                创建
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={metaOpen} onOpenChange={setMetaOpen}>
        <DialogContent className="left-1/2 top-1/2 max-h-[86vh] w-[min(720px,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl p-5">
          <DialogTitle>编辑方案信息</DialogTitle>
          <DialogDescription>人工确认后的信息才可作为正式培养方案。</DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void saveMeta(event)}>
            <Field label="方案名称">
              <Input
                required
                value={metaForm.title}
                onChange={(event) =>
                  setMetaForm((prev) => ({ ...prev, title: event.target.value }))
                }
              />
            </Field>
            <div className="grid grid-cols-3 gap-3">
              <Field label="授予学位">
                <Input
                  value={metaForm.degree}
                  onChange={(event) =>
                    setMetaForm((prev) => ({ ...prev, degree: event.target.value }))
                  }
                />
              </Field>
              <Field label="学制（年）">
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={metaForm.durationYears}
                  onChange={(event) =>
                    setMetaForm((prev) => ({ ...prev, durationYears: event.target.value }))
                  }
                />
              </Field>
              <Field label="总学分">
                <Input
                  type="number"
                  step="0.5"
                  value={metaForm.totalCredits}
                  onChange={(event) =>
                    setMetaForm((prev) => ({ ...prev, totalCredits: event.target.value }))
                  }
                />
              </Field>
            </div>
            <Field label="培养目标">
              <Textarea
                rows={6}
                value={metaForm.objectives}
                onChange={(event) =>
                  setMetaForm((prev) => ({ ...prev, objectives: event.target.value }))
                }
              />
            </Field>
            <Field label="毕业要求">
              <Textarea
                rows={6}
                value={metaForm.graduationRequirements}
                onChange={(event) =>
                  setMetaForm((prev) => ({
                    ...prev,
                    graduationRequirements: event.target.value,
                  }))
                }
              />
            </Field>
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setMetaOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={busy}>
                保存
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={courseOpen} onOpenChange={setCourseOpen}>
        <DialogContent className="left-1/2 top-1/2 max-h-[86vh] w-[min(680px,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl p-5">
          <DialogTitle>{editingCourse ? '编辑课程' : '新增课程'}</DialogTitle>
          <DialogDescription>
            原件中无法识别的字段请保持为空，由管理员核对后填写。
          </DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void saveCourse(event)}>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="课程名称">
                <Input
                  required
                  value={courseForm.name}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, name: event.target.value }))
                  }
                />
              </Field>
              <Field label="课程类别">
                <select
                  className="flex h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  value={courseForm.category}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, category: event.target.value }))
                  }
                >
                  {CATEGORY_OPTIONS.map((category) => (
                    <option key={category} value={category}>
                      {CATEGORY_LABELS[category]}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Field label="课程代码">
                <Input
                  value={courseForm.course_code}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, course_code: event.target.value }))
                  }
                />
              </Field>
              <Field label="学分">
                <Input
                  type="number"
                  step="0.5"
                  min={0}
                  value={courseForm.credits}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, credits: event.target.value }))
                  }
                />
              </Field>
              <Field label="总学时">
                <Input
                  type="number"
                  min={0}
                  value={courseForm.total_hours}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, total_hours: event.target.value }))
                  }
                />
              </Field>
              <Field label="开课学期">
                <Input
                  placeholder="1-4"
                  value={courseForm.suggested_term}
                  onChange={(event) =>
                    setCourseForm((prev) => ({
                      ...prev,
                      suggested_term: event.target.value,
                    }))
                  }
                />
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Field label="理论学时">
                <Input
                  type="number"
                  min={0}
                  value={courseForm.theory_hours}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, theory_hours: event.target.value }))
                  }
                />
              </Field>
              <Field label="实验学时">
                <Input
                  type="number"
                  min={0}
                  value={courseForm.lab_hours}
                  onChange={(event) =>
                    setCourseForm((prev) => ({ ...prev, lab_hours: event.target.value }))
                  }
                />
              </Field>
              <Field label="上机学时">
                <Input
                  type="number"
                  min={0}
                  value={courseForm.computer_hours}
                  onChange={(event) =>
                    setCourseForm((prev) => ({
                      ...prev,
                      computer_hours: event.target.value,
                    }))
                  }
                />
              </Field>
              <Field label="实践学时">
                <Input
                  type="number"
                  min={0}
                  value={courseForm.practice_hours}
                  onChange={(event) =>
                    setCourseForm((prev) => ({
                      ...prev,
                      practice_hours: event.target.value,
                    }))
                  }
                />
              </Field>
            </div>
            <Field label="课程简介">
              <Textarea
                rows={3}
                value={courseForm.description}
                onChange={(event) =>
                  setCourseForm((prev) => ({ ...prev, description: event.target.value }))
                }
              />
            </Field>
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setCourseOpen(false)}>
                取消
              </Button>
              <Button type="submit" disabled={busy}>
                保存
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={prereqCourse !== null}
        onOpenChange={(open) => {
          if (!open) setPrereqCourse(null)
        }}
      >
        <DialogContent className="left-1/2 top-1/2 w-[min(460px,92vw)] -translate-x-1/2 -translate-y-1/2 rounded-xl p-5">
          <DialogTitle>建立先修关系</DialogTitle>
          <DialogDescription>
            {prereqCourse ? `为「${prereqCourse.name}」选择先修课程` : ''}
            ，仅可选择原件有依据或已人工核实的课程。
          </DialogDescription>
          <form className="mt-4 space-y-3" onSubmit={(event) => void addPrerequisite(event)}>
            <Field label="先修课程">
              <select
                required
                className="flex h-9 w-full rounded-lg border border-input bg-card px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={prereqId}
                onChange={(event) => setPrereqId(event.target.value)}
              >
                <option value="">请选择</option>
                {detail?.courses
                  .filter(
                    (course) =>
                      course.id !== prereqCourse?.id &&
                      !prereqCourse?.prerequisites.some(
                        (item) => item.prerequisite_course_id === course.id,
                      ),
                  )
                  .map((course) => (
                    <option key={course.id} value={course.id}>
                      {course.name}（{CATEGORY_LABELS[course.category] ?? course.category}）
                    </option>
                  ))}
              </select>
            </Field>
            <div className="flex justify-end gap-2 pt-1">
              <Button
                type="button"
                variant="outline"
                onClick={() => setPrereqCourse(null)}
              >
                取消
              </Button>
              <Button type="submit" disabled={busy || !prereqId}>
                建立
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
