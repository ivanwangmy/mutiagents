import type { ReactNode } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { cn } from '../../lib/utils'

const NAV_ITEM_BASE =
  'group flex w-full items-center rounded-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/25'

const NAV_ITEM_ACTIVE = 'bg-muted font-medium text-foreground'
const NAV_ITEM_IDLE = 'text-muted-foreground hover:bg-muted/60 hover:text-foreground'

/** 侧边导航一级入口 */
export function SidebarNavItem({
  icon,
  label,
  active = false,
  compact = false,
  title,
  onClick,
}: {
  icon: ReactNode
  label: string
  active?: boolean
  compact?: boolean
  title?: string
  onClick?: () => void
}) {
  return (
    <button
      type="button"
      title={title ?? (compact ? label : undefined)}
      aria-current={active ? 'page' : undefined}
      onClick={onClick}
      className={cn(
        NAV_ITEM_BASE,
        'h-9 text-[13px]',
        compact ? 'justify-center px-0' : 'gap-2.5 px-2.5',
        active ? NAV_ITEM_ACTIVE : NAV_ITEM_IDLE,
      )}
    >
      <span
        className={cn(
          'flex h-4 w-4 shrink-0 items-center justify-center [&_svg]:h-4 [&_svg]:w-4',
          active ? 'text-foreground' : 'text-muted-foreground group-hover:text-foreground/80',
        )}
      >
        {icon}
      </span>
      {compact ? null : <span className="truncate">{label}</span>}
    </button>
  )
}

/** 侧边导航二级条目（课程、讨论等实体列表） */
export function SidebarSubItem({
  leading,
  label,
  active = false,
  compact = false,
  title,
  onClick,
}: {
  leading: ReactNode
  label: string
  active?: boolean
  compact?: boolean
  title?: string
  onClick?: () => void
}) {
  return (
    <button
      type="button"
      title={title ?? label}
      aria-current={active ? 'page' : undefined}
      onClick={onClick}
      className={cn(
        NAV_ITEM_BASE,
        'h-8 text-xs',
        compact ? 'justify-center px-0' : 'gap-2 px-2',
        active ? NAV_ITEM_ACTIVE : NAV_ITEM_IDLE,
      )}
    >
      <span
        className={cn(
          'flex h-5 w-5 shrink-0 items-center justify-center rounded text-[10px] font-semibold',
          active ? 'bg-secondary text-secondary-foreground' : 'bg-muted text-muted-foreground',
        )}
      >
        {leading}
      </span>
      {compact ? null : <span className="truncate">{label}</span>}
    </button>
  )
}

/** 侧边导航分组标题：收起状态下退化为一条分隔线 */
export function SidebarSectionLabel({
  children,
  count,
  compact = false,
}: {
  children: ReactNode
  count?: number
  compact?: boolean
}) {
  if (compact) return <div className="mx-auto mb-1.5 h-px w-6 bg-border" />
  return (
    <div className="flex items-center justify-between px-2.5 pb-1.5">
      <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-muted-foreground/80">
        {children}
      </span>
      {typeof count === 'number' ? (
        <span className="text-[10px] tabular-nums text-muted-foreground/70">{count}</span>
      ) : null}
    </div>
  )
}

/** 侧边栏收起/展开触发器 */
export function SidebarCollapseButton({
  collapsed,
  onToggle,
}: {
  collapsed: boolean
  onToggle: () => void
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      title={collapsed ? '展开侧边栏' : '收起侧边栏'}
      aria-label={collapsed ? '展开侧边栏' : '收起侧边栏'}
      className="absolute -right-3 top-[68px] flex h-6 w-6 items-center justify-center rounded-full border border-border bg-card text-muted-foreground shadow-card transition-colors hover:text-foreground"
    >
      {collapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronLeft className="h-3.5 w-3.5" />}
    </button>
  )
}
