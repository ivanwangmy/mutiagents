import {
  Brain,
  MessagesSquare,
  MoreHorizontal,
  Plus,
  Settings,
  Users,
} from 'lucide-react'
import { useClassroomStore } from '../../store/classroom'
import { cn } from '../../lib/utils'
import { BrandLockup } from '../brand/BrandLockup'
import { Button } from '../ui/button'
import { Dropdown, DropdownItem, DropdownLabel } from '../ui/dropdown'

function statusView(status: string | undefined, submitting: boolean) {
  if (submitting) return { label: '提交中', dot: 'bg-warning', text: 'text-warning' }
  switch (status) {
    case 'pending':
    case 'running':
      return { label: '讨论进行中', dot: 'bg-success', text: 'text-success' }
    case 'completed':
      return { label: '已完成', dot: 'bg-muted-foreground/40', text: 'text-muted-foreground' }
    case 'stopped':
      return { label: '已停止', dot: 'bg-warning', text: 'text-warning' }
    case 'failed':
      return { label: '失败', dot: 'bg-danger', text: 'text-danger' }
    default:
      return { label: '待提问', dot: 'bg-muted-foreground/30', text: 'text-muted-foreground' }
  }
}

export function TopNavigation({
  onNewConversation,
  onOpenHistory,
  onOpenSettings,
  onOpenAgents,
  onOpenExperiences,
}: {
  onNewConversation: () => void
  onOpenHistory: () => void
  onOpenSettings: () => void
  onOpenAgents: () => void
  onOpenExperiences: () => void
}) {
  const activeConversation = useClassroomStore((state) => state.activeConversation)
  const task = useClassroomStore((state) => state.task)
  const submitting = useClassroomStore((state) => state.submitting)
  const status = statusView(task?.status, submitting)

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border bg-card px-3 sm:px-5">
      <div className="flex min-w-0 items-center gap-2.5">
        <BrandLockup size="md" subtitle="多智能体协作空间" />
      </div>

      <div className="hidden min-w-0 flex-1 justify-center md:flex">
        {activeConversation ? (
          <div className="flex max-w-[420px] items-center gap-2 rounded-full border border-border bg-muted/50 px-3 py-1.5">
            <span className={cn('h-1.5 w-1.5 rounded-full', status.dot)} />
            <span className="truncate text-xs font-medium">{activeConversation.title}</span>
            <span className={cn('hidden text-[11px] lg:inline', status.text)}>{status.label}</span>
          </div>
        ) : (
          <span className="text-xs text-muted-foreground">尚未开始课堂</span>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-1">
        <Button size="sm" onClick={onNewConversation}>
          <Plus className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">新建对话</span>
        </Button>
        <Button variant="ghost" size="icon-sm" title="对话历史" onClick={onOpenHistory}>
          <MessagesSquare className="h-4 w-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          className="md:hidden"
          title="课堂参与者"
          onClick={onOpenAgents}
        >
          <Users className="h-4 w-4" />
        </Button>
        <Dropdown
          trigger={({ toggle, open }) => (
            <Button
              variant="ghost"
              size="icon-sm"
              title="更多"
              aria-expanded={open}
              className={cn(open && 'bg-muted text-foreground')}
              onClick={toggle}
            >
              <MoreHorizontal className="h-4 w-4" />
            </Button>
          )}
        >
          <DropdownLabel>课堂工具</DropdownLabel>
          <DropdownItem icon={<Brain className="h-3.5 w-3.5" />} onSelect={onOpenExperiences}>
            经验库
          </DropdownItem>
          <DropdownItem icon={<Settings className="h-3.5 w-3.5" />} onSelect={onOpenSettings}>
            系统设置
          </DropdownItem>
        </Dropdown>
      </div>
    </header>
  )
}
