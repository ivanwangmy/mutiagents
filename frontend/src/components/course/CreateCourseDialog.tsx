import { useState, type FormEvent } from 'react'
import { CircleAlert } from 'lucide-react'
import { Button } from '../ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../ui/dialog'
import { Field, Input, Textarea } from '../ui/input'
import { api } from '../../services/api'

const EMPTY_FORM = {
  name: '',
  term: '2026-2027-1',
  description: '',
}

/**
 * 新建课程弹窗。教师独立输入课程名称，不再强制选班级或培养方案。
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
  const [form, setForm] = useState(EMPTY_FORM)
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const handleOpenChange = (next: boolean) => {
    onOpenChange(next)
    if (next) {
      setForm(EMPTY_FORM)
      setFormError(null)
    }
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    setSubmitting(true)
    try {
      await api.createCourse({
        name: form.name.trim(),
        term: form.term.trim(),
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
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="left-1/2 top-1/2 w-[440px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-xl p-6">
        <DialogTitle>新建课程</DialogTitle>
        <DialogDescription className="mt-1">
          创建课程，开启多智能体教学与讨论。
        </DialogDescription>
        <form className="mt-5 space-y-4" onSubmit={submit}>
          <Field label="课程名称">
            <Input
              value={form.name}
              onChange={(event) => setForm((prev) => ({ ...prev, name: event.target.value }))}
              placeholder="例如：数据挖掘与商业分析"
              required
            />
          </Field>
          <Field label="学期">
            <Input
              value={form.term}
              onChange={(event) => setForm((prev) => ({ ...prev, term: event.target.value }))}
              placeholder="2026-2027-1"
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
              {submitting ? '创建中…' : '创建课程'}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
