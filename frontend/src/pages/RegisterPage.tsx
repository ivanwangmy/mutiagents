import { useState, type ChangeEvent, type FormEvent } from 'react'
import { AuthLayout } from '../components/workspace/AuthLayout'
import { Button } from '../components/ui/button'
import { Field, Input } from '../components/ui/input'
import { navigate } from '../lib/router'
import { useAuth } from '../store/auth'

export function RegisterPage() {
  const register = useAuth((state) => state.register)
  const error = useAuth((state) => state.error)
  const loading = useAuth((state) => state.loading)
  const clearError = useAuth((state) => state.clearError)
  const [form, setForm] = useState({
    email: '',
    password: '',
    confirm: '',
    name: '',
    student_no: '',
  })
  const [localError, setLocalError] = useState<string | null>(null)

  const update = (key: keyof typeof form) => (event: ChangeEvent<HTMLInputElement>) =>
    setForm((prev) => ({ ...prev, [key]: event.target.value }))

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    clearError()
    setLocalError(null)
    if (form.password.length < 8) {
      setLocalError('密码长度至少 8 位')
      return
    }
    if (form.password !== form.confirm) {
      setLocalError('两次输入的密码不一致')
      return
    }
    try {
      await register({
        email: form.email.trim(),
        password: form.password,
        name: form.name.trim(),
        student_no: form.student_no.trim() || undefined,
      })
      navigate('/')
    } catch {
      // 错误信息已在 store 中
    }
  }

  return (
    <AuthLayout
      title="注册学生账号"
      description="注册后默认为学生身份，使用教师提供的邀请码加入课程"
      footer={
        <span>
          已有账号？
          <button
            type="button"
            className="ml-1 font-medium text-primary hover:underline"
            onClick={() => navigate('/login')}
          >
            返回登录
          </button>
        </span>
      }
    >
      <form className="space-y-4" onSubmit={submit}>
        <Field label="邮箱" hint="作为登录名，注册后不可修改">
          <Input
            type="email"
            value={form.email}
            autoComplete="username"
            placeholder="name@example.com"
            onChange={update('email')}
            required
          />
        </Field>
        <Field label="姓名">
          <Input value={form.name} onChange={update('name')} required />
        </Field>
        <Field label="学号（可选）">
          <Input value={form.student_no} onChange={update('student_no')} />
        </Field>
        <Field label="密码" hint="至少 8 位">
          <Input
            type="password"
            value={form.password}
            autoComplete="new-password"
            onChange={update('password')}
            required
          />
        </Field>
        <Field label="确认密码">
          <Input
            type="password"
            value={form.confirm}
            autoComplete="new-password"
            onChange={update('confirm')}
            required
          />
        </Field>
        {localError ? <p className="text-xs text-danger">{localError}</p> : null}
        {error ? <p className="text-xs text-danger">{error}</p> : null}
        <Button type="submit" size="lg" className="w-full" disabled={loading}>
          {loading ? '注册中…' : '注册并登录'}
        </Button>
      </form>
    </AuthLayout>
  )
}
