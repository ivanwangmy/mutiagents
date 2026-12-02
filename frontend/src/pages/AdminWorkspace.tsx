import { useEffect, useState } from 'react'
import { BookOpen, GraduationCap, Search, ShieldCheck, Users } from 'lucide-react'
import { AdminKnowledgeManager } from '../components/admin/AdminKnowledgeManager'
import { CurriculumManager } from '../components/admin/CurriculumManager'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Input } from '../components/ui/input'
import { EmptyState } from '../components/ui/states'
import { Tabs } from '../components/ui/tabs'
import { api } from '../services/api'
import { initialOf } from '../lib/format'
import { ROLE_LABELS, type AdminOverview, type UserProfile } from '../types/user'

type AdminTab = 'users' | 'curriculum' | 'knowledge'

const TAB_META: Record<AdminTab, { title: string; description: string }> = {
  users: {
    title: '用户管理',
    description: '查看平台用户概况，为教师授予或撤销授课权限',
  },
  curriculum: {
    title: '专业与培养方案',
    description: '维护专业、上传培养方案原件、审核课程体系并发布版本',
  },
  knowledge: {
    title: '知识中心',
    description: '管理知识来源、审核资料并核验专业知识检索结果',
  },
}

export function AdminWorkspace() {
  const [tab, setTab] = useState<AdminTab>('users')
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<UserProfile[]>([])
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const load = async (keyword?: string) => {
    try {
      const [summary, list] = await Promise.all([api.adminOverview(), api.adminUsers(keyword)])
      setOverview(summary)
      setUsers(list)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const changeRole = async (user: UserProfile, role: 'teacher' | 'student') => {
    setNotice(null)
    try {
      await api.setUserRole(user.id, role, '管理员后台调整')
      setNotice(`${user.name} 已设为${ROLE_LABELS[role]}`)
      await load(query.trim() || undefined)
    } catch (err) {
      setError(err instanceof Error ? err.message : '角色调整失败')
    }
  }

  const tabs = [
    { value: 'users' as const, label: '用户', icon: <Users className="h-3.5 w-3.5" /> },
    { value: 'curriculum' as const, label: '培养方案', icon: <GraduationCap className="h-3.5 w-3.5" /> },
    { value: 'knowledge' as const, label: '知识中心', icon: <BookOpen className="h-3.5 w-3.5" /> },
  ]

  const metrics = [
    { label: '管理员', value: overview?.users.platform_admin ?? 0 },
    { label: '教师', value: overview?.users.teacher ?? 0 },
    { label: '学生', value: overview?.users.student ?? 0 },
    { label: '课程', value: overview?.courses ?? 0 },
  ]

  return (
    <WorkspaceShell
      title={TAB_META[tab].title}
      description={TAB_META[tab].description}
      size="wide"
      action={<Tabs items={tabs} value={tab} onChange={setTab} variant="pill" />}
    >
      {tab === 'users' ? (
        <div className="space-y-4">
          <Card>
            <CardContent className="grid grid-cols-2 divide-border/70 p-0 sm:grid-cols-4 sm:divide-x">
              {metrics.map((item) => (
                <div key={item.label} className="px-5 py-4">
                  <p className="text-[11px] text-muted-foreground">{item.label}</p>
                  <p className="mt-1 text-[22px] font-semibold leading-7 tracking-title tabular-nums">
                    {item.value}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0">
              <CardTitle>用户列表</CardTitle>
              <form
                className="flex items-center gap-2"
                onSubmit={(event) => {
                  event.preventDefault()
                  void load(query.trim() || undefined)
                }}
              >
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
                  <Input
                    className="h-8 w-[220px] pl-8 text-xs"
                    placeholder="搜索邮箱或姓名"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                </div>
                <Button type="submit" size="sm" variant="outline">
                  搜索
                </Button>
              </form>
            </CardHeader>

            {error ? (
              <p className="mx-5 mb-2 rounded-md bg-danger/10 px-3 py-2 text-xs text-danger">{error}</p>
            ) : null}
            {notice ? (
              <p className="mx-5 mb-2 rounded-md bg-success/10 px-3 py-2 text-xs text-success">{notice}</p>
            ) : null}

            <CardContent className="p-0">
              <div className="hidden grid-cols-[minmax(0,1fr)_120px_150px] items-center gap-4 border-y border-border/70 bg-muted/40 px-5 py-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground sm:grid">
                <span>用户</span>
                <span>身份</span>
                <span className="text-right">操作</span>
              </div>
              {loading ? (
                <p className="px-5 py-8 text-center text-xs text-muted-foreground">加载中…</p>
              ) : users.length === 0 ? (
                <EmptyState title="没有匹配的用户" description="尝试更换关键词，或清空搜索查看全部用户。" />
              ) : (
                <div className="divide-y divide-border/70">
                  {users.map((user) => (
                    <div
                      key={user.id}
                      className="grid items-center gap-3 px-5 py-3 transition-colors hover:bg-muted/30 sm:grid-cols-[minmax(0,1fr)_120px_150px] sm:gap-4"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-muted text-[10px] font-semibold text-muted-foreground">
                          {initialOf(user.name)}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-[13px] font-medium">{user.name}</p>
                          <p className="truncate text-[11px] text-muted-foreground">{user.email}</p>
                        </div>
                      </div>
                      <div>
                        <Badge variant={user.role === 'teacher' ? 'default' : 'outline'}>
                          {ROLE_LABELS[user.role]}
                        </Badge>
                      </div>
                      <div className="flex justify-start sm:justify-end">
                        {user.role === 'platform_admin' ? (
                          <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                            <ShieldCheck className="h-3 w-3" />
                            管理员账号
                          </span>
                        ) : user.role === 'teacher' ? (
                          <Button size="xs" variant="outline" onClick={() => changeRole(user, 'student')}>
                            撤销教师
                          </Button>
                        ) : (
                          <Button size="xs" variant="outline" onClick={() => changeRole(user, 'teacher')}>
                            授予教师
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      ) : tab === 'curriculum' ? (
        <CurriculumManager />
      ) : (
        <AdminKnowledgeManager />
      )}
    </WorkspaceShell>
  )
}
