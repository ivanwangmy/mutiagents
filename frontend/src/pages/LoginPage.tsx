import { useState, type FormEvent } from 'react'
import { AuthLayout } from '../components/workspace/AuthLayout'
import { Button } from '../components/ui/button'
import { Field, Input } from '../components/ui/input'
import { navigate } from '../lib/router'
import { useAuth } from '../store/auth'

export function LoginPage() {
  const login = useAuth((state) => state.login)
  const error = useAuth((state) => state.error)
  const loading = useAuth((state) => state.loading)
  const clearError = useAuth((state) => state.clearError)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    clearError()
    try {
      await login(email.trim(), password)
      navigate('/')
    } catch {
      // 错误信息已在 store 中
    }
  }

  return (
    <AuthLayout
      title="登录"
      description="使用学校邮箱登录，进入你的课程空间"
      footer={
        <span>
          还没有账号？
          <button
            type="button"
            className="ml-1 font-medium text-primary hover:underline"
            onClick={() => navigate('/register')}
          >
            注册学生账号
          </button>
        </span>
      }
    >
      <form className="space-y-4" onSubmit={submit}>
        <Field label="邮箱">
          <Input
            type="email"
            value={email}
            autoComplete="username"
            placeholder="name@example.com"
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </Field>
        <Field label="密码">
          <Input
            type="password"
            value={password}
            autoComplete="current-password"
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </Field>
        {error ? <p className="text-xs text-danger">{error}</p> : null}
        <Button type="submit" size="lg" className="w-full" disabled={loading}>
          {loading ? '登录中…' : '登录'}
        </Button>
      </form>
    </AuthLayout>
  )
}
