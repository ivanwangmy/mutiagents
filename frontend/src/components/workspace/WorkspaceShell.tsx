import { useEffect, useState, type ReactNode } from 'react'
import {
  BarChart3,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronRight,
  LayoutDashboard,
  LogOut,
  Menu,
  MessagesSquare,
  ShieldCheck,
  UserRound,
  Video,
  X,
} from 'lucide-react'
import { cn } from '../../lib/utils'
import { navigate, usePathname } from '../../lib/router'
import { api } from '../../services/api'
import { useAuth } from '../../store/auth'
import { initialOf } from '../../lib/format'
import { ROLE_LABELS, type CourseSummary, type UserRole } from '../../types/user'
import { Avatar } from '../ui/avatar'
import { Button } from '../ui/button'
import { Dropdown, DropdownItem, DropdownSeparator } from '../ui/dropdown'
import {
  SidebarCollapseButton,
  SidebarNavItem,
  SidebarSectionLabel,
  SidebarSubItem,
} from '../ui/sidebar'
import { BrandLogo } from '../brand/BrandMark'
import { BrandLockup } from '../brand/BrandLockup'

interface NavItem {
  label: string
  path: string
  icon: ReactNode
}

/** EduMAIS 一级导航：两个核心场景与智播课堂并列展示。 */
function navItems(role: UserRole): NavItem[] {
  const items: NavItem[] = [
    { label: '智播课堂', path: '/classroom', icon: <Video /> },
    { label: '自由讨论', path: '/discussions', icon: <MessagesSquare /> },
    { label: '课程空间', path: '/courses', icon: <BookOpen /> },
    { label: 'Agent 中心', path: '/agents', icon: <Bot /> },
    { label: '个人中心', path: '/profile', icon: <UserRound /> },
  ]
  if (role === 'platform_admin') {
    return [{ label: '管理后台', path: '/admin', icon: <ShieldCheck /> }, ...items]
  }
  if (role === 'student') {
    // 第四轮：学生个人跨课程整体学情入口。
    return [
      { label: '首页', path: '/', icon: <LayoutDashboard /> },
      { label: '整体学情', path: '/learning', icon: <BarChart3 /> },
      ...items,
    ]
  }
  return [{ label: '首页', path: '/', icon: <LayoutDashboard /> }, ...items]
}

function isActive(pathname: string, path: string): boolean {
  if (path === '/') return pathname === '/'
  if (path === '/courses') return pathname === '/courses' || pathname.startsWith('/courses/')
  return pathname === path || pathname.startsWith(`${path}/`)
}

function courseIdOf(pathname: string): string | null {
  const matched = /^\/courses\/([^/]+)/.exec(pathname)
  return matched ? matched[1] : null
}

interface Crumb {
  label: string
  path?: string
}

const TOP_LEVEL_CRUMBS: Record<string, string> = {
  '/classroom': '智播课堂',
  '/discussions': '自由讨论',
  '/courses': '课程空间',
  '/agents': 'Agent 中心',
  '/profile': '个人中心',
}

function breadcrumbs(pathname: string, role: UserRole): Crumb[] {
  const adminHome: Crumb =
    role === 'platform_admin' ? { label: '管理后台', path: '/admin' } : { label: '首页', path: '/' }

  if (pathname === '/admin') return [adminHome]
  if (pathname === '/') return [adminHome]

  const topLevel = TOP_LEVEL_CRUMBS[pathname]
  if (topLevel) return [adminHome, { label: topLevel }]

  const courseMatch = /^\/courses\/([^/]+)(?:\/(design|insights|sessions|presentations))?/.exec(pathname)
  if (courseMatch) {
    const tail = courseMatch[2]
    const crumbs: Crumb[] = [adminHome, { label: '课程空间', path: '/courses' }, { label: '课程' }]
    if (tail === 'design') crumbs.push({ label: '课程设计' })
    else if (tail === 'insights') crumbs.push({ label: '学情' })
    else if (tail === 'sessions') crumbs.push({ label: '实时课堂' })
    else if (tail === 'presentations') crumbs.push({ label: '课件阅读' })
    return crumbs
  }
  return [adminHome]
}

const SIDEBAR_KEY = 'ac:sidebar:collapsed'

export function WorkspaceShell({
  title,
  description,
  action,
  size = 'default',
  children,
}: {
  title: string
  description?: string
  action?: ReactNode
  size?: 'default' | 'wide'
  children: ReactNode
}) {
  const user = useAuth((state) => state.user)
  const logout = useAuth((state) => state.logout)
  const pathname = usePathname()
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_KEY) === '1'
    } catch {
      return false
    }
  })
  const [mobileOpen, setMobileOpen] = useState(false)
  const [courses, setCourses] = useState<CourseSummary[]>([])

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_KEY, collapsed ? '1' : '0')
    } catch {
      /* 忽略隐私模式下的存储异常 */
    }
  }, [collapsed])

  useEffect(() => {
    setMobileOpen(false)
  }, [pathname])

  useEffect(() => {
    if (!user || user.role === 'platform_admin') return
    let cancelled = false
    api
      .listCourses()
      .then((list) => {
        if (!cancelled) setCourses(list)
      })
      .catch(() => {
        /* 侧边栏课程列表为增强信息，加载失败不打断主流程 */
      })
    return () => {
      cancelled = true
    }
  }, [user])

  if (!user) return null

  const items = navItems(user.role)
  const activeCourseId = courseIdOf(pathname)
  const crumbs = breadcrumbs(pathname, user.role)
  const visibleCourses = user.role === 'platform_admin' ? [] : courses.slice(0, 8)

  const sidebar = (compact: boolean, onNavigate?: () => void) => (
    <>
      <div className={cn('flex h-14 shrink-0 items-center', compact ? 'justify-center px-2' : 'px-4')}>
        {compact ? <BrandLogo size="md" /> : <BrandLockup size="md" />}
      </div>

      <nav className="min-h-0 flex-1 overflow-y-auto px-2 pb-4 scrollbar-thin">
        <div className={cn('pt-2', compact ? 'space-y-1' : 'space-y-0.5')}>
          {items.map((item) => (
            <SidebarNavItem
              key={item.path}
              icon={item.icon}
              label={item.label}
              active={isActive(pathname, item.path)}
              compact={compact}
              onClick={() => {
                navigate(item.path)
                onNavigate?.()
              }}
            />
          ))}
        </div>

        {visibleCourses.length > 0 ? (
          <div className="mt-4">
            <SidebarSectionLabel compact={compact} count={compact ? undefined : courses.length}>
              我的课程
            </SidebarSectionLabel>
            <div className="space-y-0.5">
              {visibleCourses.map((course) => (
                <SidebarSubItem
                  key={course.id}
                  leading={initialOf(course.name)}
                  label={course.name}
                  active={activeCourseId === course.id}
                  compact={compact}
                  onClick={() => {
                    navigate(`/courses/${course.id}`)
                    onNavigate?.()
                  }}
                />
              ))}
            </div>
          </div>
        ) : null}
      </nav>

      {compact ? null : (
        <div className="shrink-0 border-t border-border/70 px-4 py-3">
          <p className="flex items-center gap-1.5 text-[10px] leading-4 text-muted-foreground/80">
            <BookOpen className="h-3 w-3" />
            {user.school_name ?? 'EduMAIS 教学工作区'} · {ROLE_LABELS[user.role]}
          </p>
        </div>
      )}
    </>
  )

  return (
    <div className="min-h-dvh bg-background">
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-border bg-sidebar transition-[width] duration-200 md:flex',
          collapsed ? 'w-[72px]' : 'w-[248px]',
        )}
      >
        {sidebar(collapsed)}
        <SidebarCollapseButton collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)} />
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 md:hidden">
          <div
            className="absolute inset-0 animate-overlay-in bg-black/40"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 flex w-[264px] animate-fade-in flex-col border-r border-border bg-sidebar">
            <div className="absolute right-2 top-2">
              <Button variant="ghost" size="icon-sm" onClick={() => setMobileOpen(false)} aria-label="关闭导航">
                <X className="h-4 w-4" />
              </Button>
            </div>
            {sidebar(false, () => setMobileOpen(false))}
          </aside>
        </div>
      ) : null}

      <div
        className={cn(
          'flex min-h-dvh flex-col transition-[padding] duration-200',
          collapsed ? 'md:pl-[72px]' : 'md:pl-[248px]',
        )}
      >
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-background/95 px-4 backdrop-blur-sm sm:px-6 lg:px-8">
          <Button
            variant="ghost"
            size="icon-sm"
            className="md:hidden"
            onClick={() => setMobileOpen(true)}
            aria-label="打开导航"
          >
            <Menu className="h-4 w-4" />
          </Button>

          <nav className="flex min-w-0 items-center gap-1 text-xs text-muted-foreground">
            {crumbs.map((crumb, index) => (
              <span key={`${crumb.label}-${index}`} className="flex min-w-0 items-center gap-1">
                {index > 0 ? <ChevronRight className="h-3 w-3 shrink-0 text-muted-foreground/50" /> : null}
                {crumb.path && index !== crumbs.length - 1 ? (
                  <button
                    type="button"
                    onClick={() => crumb.path && navigate(crumb.path)}
                    className="truncate rounded px-1 py-0.5 transition-colors hover:bg-muted hover:text-foreground"
                  >
                    {crumb.label}
                  </button>
                ) : (
                  <span className={cn('truncate px-1', index === crumbs.length - 1 && 'text-foreground/80')}>
                    {crumb.label}
                  </span>
                )}
              </span>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-2">
            <Dropdown
              trigger={({ toggle, open }) => (
                <button
                  type="button"
                  onClick={toggle}
                  aria-expanded={open}
                  className={cn(
                    'flex items-center gap-2 rounded-md border border-transparent px-1.5 py-1 transition-colors hover:bg-muted',
                    open && 'bg-muted',
                  )}
                >
                  <Avatar name={user.name} size={28} />
                  <span className="hidden max-w-[120px] truncate text-xs font-medium text-foreground/80 sm:block">
                    {user.name}
                  </span>
                  <ChevronDown className="hidden h-3 w-3 text-muted-foreground sm:block" />
                </button>
              )}
            >
              <div className="px-2.5 py-2">
                <p className="truncate text-[13px] font-medium">{user.name}</p>
                <p className="truncate text-[11px] text-muted-foreground">
                  {ROLE_LABELS[user.role]} · {user.email}
                </p>
              </div>
              <DropdownSeparator />
              <DropdownItem icon={<UserRound className="h-3.5 w-3.5" />} onSelect={() => navigate('/profile')}>
                个人资料
              </DropdownItem>
              <DropdownItem
                danger
                icon={<LogOut className="h-3.5 w-3.5" />}
                onSelect={() => {
                  void logout().then(() => navigate('/login'))
                }}
              >
                退出登录
              </DropdownItem>
            </Dropdown>
          </div>
        </header>

        <main
          className={cn(
            'mx-auto w-full flex-1 px-4 py-6 sm:px-6 lg:px-8',
            size === 'wide' ? 'max-w-[1320px]' : 'max-w-[1180px]',
          )}
        >
          <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h1 className="text-page-title">{title}</h1>
              {description ? (
                <p className="mt-1 max-w-2xl text-page-desc">{description}</p>
              ) : null}
            </div>
            {action ? <div className="flex shrink-0 items-center gap-2">{action}</div> : null}
          </div>
          {children}
        </main>
      </div>
    </div>
  )
}
