import { useState, type FormEvent, type ReactNode } from 'react'
import {
  BookOpen,
  Building2,
  KeyRound,
  MessagesSquare,
  MonitorPlay,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { PasswordForm } from '../components/account/PasswordForm'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Field, Input } from '../components/ui/input'
import { initialOf } from '../lib/format'
import { navigate } from '../lib/router'
import { useAuth } from '../store/auth'
import { ROLE_LABELS } from '../types/user'

function InfoRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border/60 py-2.5 last:border-0">
      <span className="shrink-0 text-xs text-muted-foreground">{label}</span>
      <span className="min-w-0 text-right text-xs font-medium text-foreground/90">{children}</span>
    </div>
  )
}

function EntryLink({
  icon,
  label,
  description,
  onClick,
}: {
  icon: ReactNode
  label: string
  description: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-muted/50"
    >
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary-soft text-primary">
        {icon}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-xs font-medium">{label}</span>
        <span className="mt-0.5 block truncate text-[10px] text-muted-foreground">{description}</span>
      </span>
    </button>
  )
}

export function ProfilePage() {
  const user = useAuth((state) => state.user)
  const updateProfile = useAuth((state) => state.updateProfile)
  const [name, setName] = useState(user?.name ?? '')
  const [studentNo, setStudentNo] = useState(user?.student_no ?? '')
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!user) return null

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setMessage(null)
    setError(null)
    setBusy(true)
    try {
      await updateProfile({
        name: name.trim(),
        student_no: studentNo.trim(),
      })
      setMessage('资料已更新')
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <WorkspaceShell title="个人中心" description="管理账号信息、基础资料与账号安全">
      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-col items-center px-5 pb-5 pt-7 text-center">
              <span className="flex h-16 w-16 items-center justify-center rounded-full bg-primary-soft text-xl font-semibold text-primary">
                {initialOf(user.name)}
              </span>
              <p className="mt-3 text-[15px] font-semibold tracking-title">{user.name}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{user.email}</p>
              <Badge className="mt-2.5">{ROLE_LABELS[user.role]}</Badge>

              <div className="mt-5 w-full space-y-2.5 border-t border-border/70 pt-4 text-left">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">账号状态</span>
                  <span className="font-medium">{user.status === 'active' ? '正常' : user.status}</span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">
                    {user.role === 'student' ? '学号' : '工号'}
                  </span>
                  <span className="font-medium">
                    {user.role === 'student' ? user.student_no || '—' : user.employee_no || '—'}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">最近登录</span>
                  <span className="font-medium">
                    {user.last_login_at ? new Date(user.last_login_at).toLocaleDateString('zh-CN') : '—'}
                  </span>
                </div>
              </div>
            </CardContent>
          </Card>

          <div className="flex gap-2.5 rounded-lg border border-border bg-muted/40 px-4 py-3">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            <p className="text-[11px] leading-5 text-muted-foreground">
              邮箱与身份由平台统一管理。如需教师权限，请联系平台管理员授予。
            </p>
          </div>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-xs">常用入口</CardTitle>
            </CardHeader>
            <CardContent className="space-y-0.5">
              <EntryLink
                icon={<BookOpen className="h-3.5 w-3.5" />}
                label="我的课程"
                description="课程资料、成员与课程知识"
                onClick={() => navigate('/courses')}
              />
              <EntryLink
                icon={<MonitorPlay className="h-3.5 w-3.5" />}
                label={user.role === 'teacher' ? '我的智播课堂' : '我的课堂'}
                description={user.role === 'teacher' ? '创建与管理课堂' : '进入课堂与历史回放'}
                onClick={() => navigate('/classroom')}
              />
              <EntryLink
                icon={<MessagesSquare className="h-3.5 w-3.5" />}
                label="我的讨论"
                description="自由讨论历史与继续讨论"
                onClick={() => navigate('/discussions')}
              />
            </CardContent>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2">
                <Building2 className="h-3.5 w-3.5 text-primary" />
                学校与身份
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex flex-col">
                <InfoRow label="学校">{user.school_name || '—'}</InfoRow>
                <InfoRow label="学院">{user.college_name || '—'}</InfoRow>
                <InfoRow label="专业">{user.major_name || '未分配'}</InfoRow>
                <InfoRow label="身份">{ROLE_LABELS[user.role]}</InfoRow>
                {user.role === 'student' ? (
                  <InfoRow label="学号">{user.student_no || '—'}</InfoRow>
                ) : (
                  <InfoRow label="工号">{user.employee_no || '—'}</InfoRow>
                )}
              </div>
              <p className="mt-3 text-[10px] leading-4 text-muted-foreground">
                学校、学院与专业由平台管理员维护；学号与工号用于课程名单核对。
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <UserRound className="h-3.5 w-3.5 text-primary" />
                基础资料
              </CardTitle>
            </CardHeader>
            <CardContent>
              <form className="max-w-md space-y-4" onSubmit={submit}>
                <Field label="姓名">
                  <Input value={name} onChange={(event) => setName(event.target.value)} />
                </Field>
                <Field label="学号" hint="可选，用于教师核对名单">
                  <Input
                    value={studentNo}
                    onChange={(event) => setStudentNo(event.target.value)}
                    placeholder="例如 2024210301"
                  />
                </Field>
                {message ? <p className="text-xs text-success">{message}</p> : null}
                {error ? <p className="text-xs text-danger">{error}</p> : null}
                <Button type="submit" disabled={busy}>
                  {busy ? '保存中…' : '保存资料'}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <KeyRound className="h-3.5 w-3.5 text-primary" />
                修改密码
              </CardTitle>
            </CardHeader>
            <CardContent>
              <PasswordForm />
            </CardContent>
          </Card>
        </div>
      </div>
    </WorkspaceShell>
  )
}
