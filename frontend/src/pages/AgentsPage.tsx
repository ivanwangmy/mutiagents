import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, Bot, Check, MessagesSquare, Search, Wrench } from 'lucide-react'
import { WorkspaceShell } from '../components/workspace/WorkspaceShell'
import { AgentAvatar } from '../components/classroom/AgentAvatar'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../components/ui/dialog'
import { Input } from '../components/ui/input'
import { EmptyState, ErrorState } from '../components/ui/states'
import { Skeleton } from '../components/ui/skeleton'
import { Tabs } from '../components/ui/tabs'
import { cn } from '../lib/utils'
import { navigate } from '../lib/router'
import { api } from '../services/api'
import type { AgentSummary } from '../types/classroom'

const MAX_SELECTION = 3

/**
 * Agent 中心：统一展示平台已注册的 Agent 资源。
 * 数据完全来自后端注册表，前端不写死任何 Agent；课堂与讨论都复用同一份资源。
 */
export function AgentsPage() {
  const [agents, setAgents] = useState<AgentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [role, setRole] = useState('all')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .listAgents()
      .then((list) => {
        if (!cancelled) setAgents(list)
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Agent 列表加载失败')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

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

  const active = agents.find((agent) => agent.id === activeId) ?? null
  const selectedAgents = agents.filter((agent) => selectedIds.includes(agent.id))

  const toggleSelection = (agentId: string) => {
    setNotice(null)
    setSelectedIds((current) => {
      if (current.includes(agentId)) return current.filter((id) => id !== agentId)
      if (current.length >= MAX_SELECTION) {
        setNotice(`当前最多组合 ${MAX_SELECTION} 位 Agent（与讨论参与者上限一致）`)
        return current
      }
      return [...current, agentId]
    })
  }

  const startDiscussion = () => {
    if (selectedIds.length === 0) return
    navigate(`/discussions?agents=${selectedIds.join(',')}`)
  }

  return (
    <WorkspaceShell
      title="Agent 中心"
      description="查看平台已注册的 Agent，选择组合并直接发起讨论"
      action={
        <Button onClick={() => navigate('/discussions')}>
          <MessagesSquare className="h-4 w-4" />
          发起自由讨论
        </Button>
      }
    >
      {error ? <ErrorState message={error} className="mb-4" /> : null}

      <section className="mb-5 flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative w-full lg:max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索名称、身份或能力"
            aria-label="搜索 Agent"
            className="pl-9"
          />
        </div>
        <Tabs
          items={[
            { value: 'all', label: '全部' },
            ...roles.map((item) => ({ value: item, label: item })),
          ]}
          value={role}
          onChange={setRole}
          variant="pill"
          className="max-w-full overflow-x-auto"
        />
        <span className="shrink-0 text-xs text-muted-foreground lg:ml-auto">
          {visible.length} / {agents.length}
        </span>
      </section>

      {notice ? (
        <p className="mb-3 rounded-md border border-warning/20 bg-warning/10 px-3 py-2 text-[11px] text-warning">
          {notice}
        </p>
      ) : null}

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-[168px] rounded-xl border border-border" />
          ))}
        </div>
      ) : visible.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border bg-card/60">
          <EmptyState
            icon={<Bot className="h-4 w-4" />}
            title={agents.length === 0 ? '暂无可用 Agent' : '没有匹配的 Agent'}
            description={
              agents.length === 0
                ? '后端尚未注册 Agent，注册后会自动出现在这里，无需修改前端页面。'
                : '尝试更换关键词或切换身份筛选。'
            }
          />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {visible.map((agent) => {
            const selected = selectedIds.includes(agent.id)
            return (
              <Card
                key={agent.id}
                onClick={() => setActiveId(agent.id)}
                className={cn(
                  'group flex cursor-pointer flex-col p-4 transition-[border-color,box-shadow] hover:shadow-card-hover',
                  selected ? 'border-foreground/40' : 'hover:border-input',
                )}
              >
                <div className="flex items-start gap-3">
                  <AgentAvatar agent={agent} size="lg" />
                  <div className="min-w-0 flex-1">
                    <h3 className="truncate text-section-title">{agent.name}</h3>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <Badge variant="outline">{agent.role_label}</Badge>
                      <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
                        <span className="h-1.5 w-1.5 rounded-full bg-success" />
                        已注册
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label={selected ? '从组合中移除' : '加入组合'}
                    aria-pressed={selected}
                    title={selected ? '从组合中移除' : '加入组合'}
                    onClick={(event) => {
                      event.stopPropagation()
                      toggleSelection(agent.id)
                    }}
                    className={cn(
                      'mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md border transition-colors',
                      selected
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-card text-transparent hover:border-input',
                    )}
                  >
                    <Check className="h-3 w-3" />
                  </button>
                </div>

                <p className="mt-3 line-clamp-2 text-caption">{agent.short_description}</p>

                {agent.personality_tags.length > 0 ? (
                  <p className="mt-3 truncate text-[11px] text-muted-foreground">
                    {agent.personality_tags.slice(0, 3).join(' · ')}
                  </p>
                ) : null}

                <div className="mt-auto flex items-center justify-between border-t border-border/70 pt-3 text-[11px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1">
                    <Wrench className="h-3 w-3" />
                    {agent.skills.length} 项能力 · {agent.runtime.model}
                  </span>
                  <span className="inline-flex items-center gap-1 font-medium text-foreground/70 transition-colors group-hover:text-foreground">
                    查看详情
                    <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
                  </span>
                </div>
              </Card>
            )
          })}
        </div>
      )}

      {selectedIds.length > 0 ? (
        <div className="sticky bottom-4 z-10 mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card/95 px-4 py-3 shadow-pop backdrop-blur">
          <span className="flex items-center gap-1.5">
            <span className="flex -space-x-1.5">
              {selectedAgents.map((agent) => (
                <AgentAvatar key={agent.id} agent={agent} size="sm" />
              ))}
            </span>
            <span className="text-xs font-medium">
              已选 {selectedAgents.map((agent) => agent.name).join(' · ')}
            </span>
          </span>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={() => setSelectedIds([])}>
              清空
            </Button>
            <Button size="sm" onClick={startDiscussion}>
              <MessagesSquare className="h-3.5 w-3.5" />
              用这组 Agent 发起讨论
            </Button>
          </div>
        </div>
      ) : null}

      <Dialog open={active !== null} onOpenChange={(open) => (open ? null : setActiveId(null))}>
        <DialogContent className="left-1/2 top-1/2 max-h-[82vh] w-[520px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl p-6 scrollbar-thin">
          {active ? (
            <>
              <div className="flex items-center gap-3">
                <AgentAvatar agent={active} size="xl" />
                <div className="min-w-0">
                  <DialogTitle>{active.name}</DialogTitle>
                  <DialogDescription className="mt-1">
                    {active.role_label} · 运行模型 {active.runtime.model}
                  </DialogDescription>
                </div>
              </div>

              <p className="mt-4 text-body">{active.introduction}</p>

              {active.personality_tags.length > 0 ? (
                <div className="mt-3 flex flex-wrap gap-1">
                  {active.personality_tags.map((tag) => (
                    <Badge key={tag} variant="neutral">
                      {tag}
                    </Badge>
                  ))}
                </div>
              ) : null}

              <h4 className="mt-5 text-block-title">能力</h4>
              <ul className="mt-1 divide-y divide-border">
                {active.skills.map((skill) => (
                  <li key={skill.name} className="py-3">
                    <p className="text-xs font-medium text-foreground">{skill.name}</p>
                    <p className="mt-0.5 text-[11px] leading-5 text-muted-foreground">{skill.description}</p>
                  </li>
                ))}
                {active.skills.length === 0 ? (
                  <li className="text-[11px] text-muted-foreground">该 Agent 暂未配置能力模块。</li>
                ) : null}
              </ul>

              <h4 className="mt-5 text-block-title">工具权限</h4>
              <div className="mt-2 flex flex-wrap gap-1">
                {active.tool_permissions.length > 0 ? (
                  active.tool_permissions.map((tool) => (
                    <Badge key={tool} variant="outline">
                      {tool}
                    </Badge>
                  ))
                ) : (
                  <span className="text-[11px] text-muted-foreground">未授予额外工具。</span>
                )}
              </div>

              <p className="mt-5 rounded-md bg-muted/50 px-3 py-2 text-[11px] leading-5 text-muted-foreground">
                Agent 由后端注册表统一配置，课堂与讨论共用同一份资源；暂不支持在页面上修改 Agent 配置。
              </p>

              <div className="mt-5 flex justify-end gap-2">
                <Button variant="outline" onClick={() => setActiveId(null)}>
                  关闭
                </Button>
                <Button
                  onClick={() => {
                    setActiveId(null)
                    navigate(`/discussions?agents=${active.id}`)
                  }}
                >
                  <MessagesSquare className="h-4 w-4" />
                  用该 Agent 发起讨论
                </Button>
              </div>
            </>
          ) : null}
        </DialogContent>
      </Dialog>
    </WorkspaceShell>
  )
}
