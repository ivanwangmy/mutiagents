import { useState, type FormEvent } from 'react'
import { CircleAlert } from 'lucide-react'
import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../ui/dialog'
import { Field, Input, Select, Textarea } from '../ui/input'
import { api } from '../../services/api'
import type { CurriculumOption } from '../../types/user'

const EMPTY_FORM = {
  curriculumCourseId: '',
  name: '',
  term: '2024-2025-1',
  className: '',
  description: '',
}

/**
 * 从已发布的培养方案创建教学班。
 * 首页与课程空间共用同一入口，避免两处各写一套表单。
 */
export function CreateCourseDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated?: () => void | Promise<void>
}) {
  const [options, setOptions] = useState<CurriculumOption[]>([])
  const [form, setForm] = useState(EMPTY_FORM)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const handleOpenChange = async (next: boolean) => {
    onOpenChange(next)
    if (!next || options.length > 0) return
    try {
      const list = await api.curriculumOptions()
      setOptions(list)
      if (list.length > 0) {
        const first = list[0]
        setForm((prev) => ({
          ...prev,
          curriculumCourseId: first.id,
          name: first.name,
          term: first.suggested_term ? `2024-2025-${first.suggested_term}` : prev.term,
        }))
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '培养方案课程加载失败')
    }
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    if (!form.curriculumCourseId) {
      setFormError('请选择培养方案课程')
      return
    }
    setSubmitting(true)
    try {
      await api.createCourse({
        name: form.name.trim(),
        term: form.term.trim(),
        class_name: form.className.trim(),
        curriculum_course_id: form.curriculumCourseId,
        description: form.description.trim() || undefined,
      })
      setForm(EMPTY_FORM)
      onOpenChange(false)
      await onCreated?.()
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '创建失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => void handleOpenChange(next)}>
      <DialogContent className="left-1/2 top-1/2 w-[440px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-xl p-6">
        <DialogTitle>新建课程</DialogTitle>
        <DialogDescription className="mt-1">
          从已发布的培养方案中选择课程，创建本学期教学班。
        </DialogDescription>
        <form className="mt-5 space-y-4" onSubmit={submit}>
          <Field label="培养方案课程">
            <Select
              value={form.curriculumCourseId}
              onChange={(event) => {
                const selected = options.find((item) => item.id === event.target.value)
                setForm((prev) => ({
                  ...prev,
                  curriculumCourseId: event.target.value,
                  name: selected ? selected.name : prev.name,
                }))
              }}
              required
            >
              <option value="">请选择</option>
              {options.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.name}（{option.version_code}，{option.credits ?? '—'} 学分）
                </option>
              ))}
            </Select>
          </Field>
          <Field label="课程名称">
            <Input
              value={form.name}
              onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
              required
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="学期">
              <Input
                value={form.term}
                onChange={(event) => setForm((prev) => ({ ...prev, term: event.target.value }))}
                placeholder="2024-2025-1"
                required
              />
            </Field>
            <Field label="班级">
              <Input
                value={form.className}
                onChange={(event) => setForm((prev) => ({ ...prev, className: event.target.value }))}
                placeholder="智能商务 1 班"
                required
              />
            </Field>
          </div>
          <Field label="课程简介（可选）">
            <Textarea
              value={form.description}
              onChange={(event) => setForm((prev) => ({ ...prev, description: event.target.value }))}
            />
          </Field>
          {formError ? (
            <p className="flex items-center gap-1.5 text-xs text-danger">
              <CircleAlert className="h-3.5 w-3.5" />
              {formError}
            </p>
          ) : null}
          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              取消
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? '创建中…' : '创建课程'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
