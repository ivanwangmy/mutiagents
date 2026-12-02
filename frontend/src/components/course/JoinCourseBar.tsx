import { useState, type FormEvent } from 'react'
import { CircleAlert, CircleCheck, Ticket } from 'lucide-react'
import { Button } from '../ui/button'
import { Input } from '../ui/input'
import { api } from '../../services/api'

/** 学生用邀请码加入课程。首页与课程空间共用。 */
export function JoinCourseBar({ onJoined }: { onJoined?: () => void | Promise<void> }) {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setMessage(null)
    setError(null)
    if (!code.trim()) return
    setBusy(true)
    try {
      const result = await api.joinCourse(code.trim().toUpperCase())
      setCode('')
      setMessage(
        result.already_member
          ? `你已在《${result.course.name}》中，无需重复加入`
          : `已加入《${result.course.name}》`,
      )
      await onJoined?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : '加入失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 shadow-card sm:flex-row sm:items-center"
      onSubmit={submit}
    >
      <div className="flex items-center gap-2.5 sm:w-[180px]">
        <span className="flex h-8 w-8 items-center justify-center rounded-md bg-primary-soft text-primary">
          <Ticket className="h-4 w-4" />
        </span>
        <div className="min-w-0">
          <p className="text-xs font-medium">加入课程</p>
          <p className="truncate text-[11px] text-muted-foreground">输入教师提供的邀请码</p>
        </div>
      </div>
      <Input
        value={code}
        onChange={(event) => setCode(event.target.value.toUpperCase())}
        placeholder="10 位邀请码"
        className="font-mono tracking-[0.18em] sm:max-w-[280px]"
        maxLength={32}
        aria-label="课程邀请码"
      />
      <Button type="submit" disabled={busy || !code.trim()}>
        {busy ? '加入中…' : '加入课程'}
      </Button>
      {message ? (
        <p className="flex items-center gap-1.5 text-[11px] text-success sm:ml-auto">
          <CircleCheck className="h-3.5 w-3.5" />
          {message}
        </p>
      ) : null}
      {error ? (
        <p className="flex items-center gap-1.5 text-[11px] text-danger sm:ml-auto">
          <CircleAlert className="h-3.5 w-3.5" />
          {error}
        </p>
      ) : null}
    </form>
  )
}
