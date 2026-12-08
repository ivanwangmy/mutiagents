import { useEffect, useState, type FormEvent } from 'react'
import { CircleAlert } from 'lucide-react'
import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../ui/dialog'
import { Field, Input, Textarea } from '../ui/input'
import { api } from '../../services/api'
import type { CourseSummary } from '../../types/user'

/**
 * 编辑课程弹窗。打开时自动填充当前课程信息，支持修改名称/学期/简介。
 */
export function EditCourseDialog({
  course,
  open,
  onOpenChange,
  onSaved,
}: {
  course: CourseSummary | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSaved?: () => void | Promise<void>
}) {
  const [form, setForm] = useState({ name: '', term: '', description: '' })
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (open && course) {
      setForm({
        name: course.name,
        term: course.term,
        description: course.description ?? '',
      })
      setFormError(null)
    }
  }, [open, course])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!course) return
    setFormError(null)
    setSubmitting(true)
    try {
      await api.updateCourse(course.id, {
        name: form.name.trim(),
        term: form.term.trim(),
        description: form.description.trim() || undefined,
      })
      onOpenChange(false)
      await onSaved?.()
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '保存失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="left-1/2 top-1/2 w-[440px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-xl p-6">
        <DialogTitle>编辑课程</DialogTitle>
        <DialogDescription className="mt-1">修改课程名称、学期或简介。</DialogDescription>
        <form className="mt-5 space-y-4" onSubmit={submit}>
          <Field label="课程名称">
            <Input
              value={form.name}
              onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
              required
            />
          </Field>
          <Field label="学期">
            <Input
              value={form.term}
              onChange={(event) => setForm((prev) => ({ ...prev, term: event.target.value }))}
              required
            />
          </Field>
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
              {submitting ? '保存中…' : '保存'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
