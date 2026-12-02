import { useState, type FormEvent } from 'react'
import { navigate } from '../../lib/router'
import { useAuth } from '../../store/auth'
import { Button } from '../ui/button'
import { Field, Input } from '../ui/input'

export function PasswordForm({ submitLabel = '修改密码' }: { submitLabel?: string }) {
  const changePassword = useAuth((state) => state.changePassword)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  if (done) {
    return (
      <div className="rounded-lg border border-success/20 bg-success/10 p-4 text-[13px] leading-6 text-success">
        <p>密码已修改，全部会话已失效，请重新登录。</p>
        <Button className="mt-3" size="sm" onClick={() => navigate('/login')}>
          前往登录
        </Button>
      </div>
    )
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    if (next.length < 8) {
      setError('新密码长度至少 8 位')
      return
    }
    if (next !== confirm) {
      setError('两次输入的新密码不一致')
      return
    }
    setBusy(true)
    try {
      await changePassword(current, next)
      setDone(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : '修改失败，请稍后重试')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="max-w-md space-y-4" onSubmit={submit}>
      <Field label="当前密码">
        <Input
          type="password"
          value={current}
          autoComplete="current-password"
          onChange={(event) => setCurrent(event.target.value)}
          required
        />
      </Field>
      <Field label="新密码" hint="至少 8 位，不能与当前密码相同">
        <Input
          type="password"
          value={next}
          autoComplete="new-password"
          onChange={(event) => setNext(event.target.value)}
          required
        />
      </Field>
      <Field label="确认新密码">
        <Input
          type="password"
          value={confirm}
          autoComplete="new-password"
          onChange={(event) => setConfirm(event.target.value)}
          required
        />
      </Field>
      {error ? <p className="text-xs text-danger">{error}</p> : null}
      <Button type="submit" disabled={busy}>
        {busy ? '提交中…' : submitLabel}
      </Button>
    </form>
  )
}
