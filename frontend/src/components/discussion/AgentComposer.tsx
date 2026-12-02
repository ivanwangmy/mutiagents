import { useMemo, useState } from 'react'
import { Check, Info, Search, Users } from 'lucide-react'
import { cn } from '../../lib/utils'
import type { AgentLiveStatus, AgentSummary } from '../../types/classroom'
import { AgentAvatar } from '../classroom/AgentAvatar'
import { AgentProfile } from '../classroom/AgentProfile'
import { Button } from '../ui/button'
import { Input } from '../ui/input'

const LIVE_LABELS: Record<string, { label: string; className: string }> = {
  thinking: { label: '处理中', className: 'bg-info/10 text-info' },
  speaking: { label: '发言中', className: 'bg-success/10 text-success' },
  tool_calling: { label: '调用工具', className: 'bg-primary-soft text-primary' },
  waiting: { label: '等待中', className: 'bg-warning/10 text-warning' },
  completed: { label: '已完成', className: 'bg-muted text-muted-foreground' },
  failed: { label: '失败', className: 'bg-danger/10 text-danger' },
  stopped: { label: '已停止', className: 'bg-warning/10 text-warning' },
}

/**
 * 自由讨论的 Agent 选择器：搜索、按角色筛选、单选/多选/全选，数据全部来自后端 Agent 注册表。
 */
export function AgentComposer({
  agents,
  selectedIds,
  onToggle,
  onSelectMany,
  disabled = false,
  disabledHint,
  footerHint,
  max = 3,
  liveStatuses,
  variant = 'default',
}: {
  agents: AgentSummary[]
  selectedIds: string[]
  onToggle: (agentId: string) => void
  onSelectMany?: (agentIds: string[]) => void
  disabled?: boolean
  disabledHint?: string
  footerHint?: string
  max?: number
  liveStatuses?: Record<string, AgentLiveStatus>
  variant?: 'default' | 'compact'
}) {
  const [query, setQuery] = useState('')
  const [role, setRole] = useState<string>('all')
  const [profileAgent, setProfileAgent] = useState<AgentSummary | null>(null)

  const roles = useMemo(() => {
    const labels = new Set<string>()
    agents.forEach((agent) => labels.add(agent.role_label))
    return Array.from(labels)
  }, [agents])

  const visible = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    return agents.filter((agent) => {
      if (role !== 'all' && agent.role_label !== role) return false
      if (!keyword) return true
      return (
        agent.name.toLowerCase().includes(keyword) ||
        agent.role_label.toLowerCase().includes(keyword) ||
        agent.short_description.toLowerCase().includes(keyword) ||
        agent.personality_tags.some((tag) => tag.toLowerCase().includes(keyword)) ||
        agent.skills.some((skill) => skill.name.toLowerCase().includes(keyword))
      )
    })
  }, [agents, query, role])

  const selectAll = () => {
    if (!onSelectMany) return
    onSelectMany(agents.slice(0, max).map((agent) => agent.id))
  }

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
          <Users className="h-3.5 w-3.5" />
          参与 Agent
        </h3>
        <span className="text-[11px] text-muted-foreground">
          已选 {selectedIds.length}/{Math.min(max, Math.max(agents.length, 1))}
        </span>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜索 Agent 名称、角色或能力"
          aria-label="搜索 Agent"
          className="h-8 pl-8 text-xs"
        />
      </div>

      {roles.length > 1 ? (
        <div className="flex flex-wrap gap-1">
          {['all', ...roles].map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setRole(item)}
              className={cn(
                'rounded-full border px-2 py-0.5 text-[10px] transition-colors',
                role === item
                  ? 'border-primary/30 bg-primary-soft text-primary'
                  : 'border-border bg-card text-muted-foreground hover:border-input',
              )}
            >
              {item === 'all' ? '全部角色' : item}
            </button>
          ))}
        </div>
      ) : null}

      {onSelectMany ? (
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="xs"
            disabled={disabled || agents.length === 0}
            onClick={selectAll}
          >
            全选
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            disabled={disabled || selectedIds.length === 0}
            onClick={() => onSelectMany([])}
          >
            清空
          </Button>
        </div>
      ) : null}

      {agents.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-[11px] text-muted-foreground">
          正在加载 Agent 配置…
        </p>
      ) : visible.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-[11px] text-muted-foreground">
          没有匹配当前筛选条件的 Agent
        </p>
      ) : (
        <div className={cn('space-y-1.5', variant === 'compact' && 'max-h-[280px] overflow-y-auto pr-1 scrollbar-thin')}>
          {visible.map((agent) => {
            const selected = selectedIds.includes(agent.id)
            const live = selected ? liveStatuses?.[agent.id] : undefined
            const badge = live ? LIVE_LABELS[live.status] : undefined
            return (
              <div
                key={agent.id}
                role="button"
                tabIndex={disabled ? -1 : 0}
                aria-pressed={selected}
                title={disabled ? disabledHint : undefined}
                onClick={disabled ? undefined : () => onToggle(agent.id)}
                onKeyDown={(event) => {
                  if (disabled) return
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    onToggle(agent.id)
                  }
                }}
                className={cn(
                  'group rounded-lg border px-2.5 py-2 transition-colors',
                  selected
                    ? 'border-primary/30 bg-primary-soft/50'
                    : 'border-border bg-card hover:border-input hover:bg-muted/40',
                  disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer',
                )}
              >
                <div className="flex items-start gap-2.5">
                  <AgentAvatar agent={agent} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="truncate text-xs font-medium">{agent.name}</span>
                      <span className="shrink-0 rounded-full border border-border bg-card px-1.5 py-0.5 text-[10px] text-muted-foreground">
                        {agent.role_label}
                      </span>
                      {badge ? (
                        <span className={cn('shrink-0 rounded-full px-1.5 py-0.5 text-[10px]', badge.className)}>
                          {badge.label}
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-[10px] leading-4 text-muted-foreground">
                      {agent.short_description}
                    </p>
                    <div className="mt-1 flex flex-wrap items-center gap-1">
                      {agent.personality_tags.slice(0, 2).map((tag) => (
                        <span key={tag} className="rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {tag}
                        </span>
                      ))}
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation()
                          setProfileAgent(agent)
                        }}
                        className="ml-auto inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[10px] text-muted-foreground transition-colors hover:bg-card hover:text-primary"
                      >
                        <Info className="h-2.5 w-2.5" />
                        资料
                      </button>
                    </div>
                  </div>
                  <span
                    className={cn(
                      'mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border',
                      selected
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-card text-transparent',
                    )}
                  >
                    <Check className="h-2.5 w-2.5" />
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      )}

      <p className="text-[10px] leading-4 text-muted-foreground">
        {disabled && disabledHint
          ? disabledHint
          : footerHint ?? `Agent 数据来自后端注册表，当前最多可同时参与 ${max} 位。`}
      </p>

      <AgentProfile
        agent={profileAgent}
        open={profileAgent !== null}
        onOpenChange={(open) => {
          if (!open) setProfileAgent(null)
        }}
        selected={profileAgent ? selectedIds.includes(profileAgent.id) : false}
        onToggle={() => {
          if (profileAgent && !disabled) onToggle(profileAgent.id)
        }}
      />
    </div>
  )
}
