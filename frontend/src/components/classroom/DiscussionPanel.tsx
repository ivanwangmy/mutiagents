import { useClassroomStore } from '../../store/classroom'
import { AgentAvatar } from './AgentAvatar'
import { MessageList } from './MessageList'
import { QuestionInput } from './QuestionInput'

export function DiscussionPanel({
  onNewConversation,
  heading = '课堂讨论',
  emptyHint,
  readOnly = false,
  readOnlyHint,
}: {
  onNewConversation: () => void
  heading?: string
  emptyHint?: string
  readOnly?: boolean
  readOnlyHint?: string
}) {
  const agents = useClassroomStore((state) => state.agents)
  const activeConversation = useClassroomStore((state) => state.activeConversation)
  const selectedAgentIds = useClassroomStore((state) => state.selectedAgentIds)

  const participants = agents.filter((agent) => selectedAgentIds.includes(agent.id))

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-card">
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-border/70 px-4 py-2.5">
        <div className="min-w-0">
          <h2 className="truncate text-[13px] font-semibold leading-5 tracking-title">{heading}</h2>
          <p className="mt-0.5 truncate text-[11px] leading-4 text-muted-foreground">
            {activeConversation
              ? `${activeConversation.title} · ${participants.length} 位参与者`
              : '选择参与者后开始课堂'}
          </p>
        </div>
        <div className="flex shrink-0 -space-x-1.5">
          {participants.map((agent) => (
            <AgentAvatar key={agent.id} agent={agent} size="sm" />
          ))}
        </div>
      </div>

      <MessageList onNewConversation={onNewConversation} emptyHint={emptyHint} />
      <QuestionInput readOnly={readOnly} readOnlyHint={readOnlyHint} />
    </section>
  )
}
