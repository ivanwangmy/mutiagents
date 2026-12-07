import { useEffect, useRef, useState } from 'react'
import { CircleExclamationPoint, RotateCcw, SendHorizontal, Square, X } from 'lucide-react'
import { useClassroomStore, selectIsRunning } from '../../store/classroom'
import { AgentAvatar } from './AgentAvatar'
import { Button } from '../ui/button'
import { followupDrafts } from '../../lib/answerPresentation'

export function QuestionInput({
  readOnly = false,
  readOnlyHint,
  variant = 'classroom',
}: {
  readOnly?: boolean
  readOnlyHint?: string
  variant?: 'classroom' | 'discussion'
}) {
  const [value, setValue] = useState('')
  const composingRef = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  const agents = useClassroomStore((state) => state.agents)
  const selectedAgentIds = useClassroomStore((state) => state.selectedAgentIds)
  const activeConversation = useClassroomStore((state) => state.activeConversation)
  const task = useClassroomStore((state) => state.task)
  const submitting = useClassroomStore((state) => state.submitting)
  const error = useClassroomStore((state) => state.error)
  const clearError = useClassroomStore((state) => state.clearError)
  const sendMessage = useClassroomStore((state) => state.sendMessage)
  const stopGeneration = useClassroomStore((state) => state.stopGeneration)
  const resumeGeneration = useClassroomStore((state) => state.resumeGeneration)
  const isRunning = useClassroomStore(selectIsRunning)
  const messages = useClassroomStore((state) => state.messages)

  const participants = agents.filter((agent) => selectedAgentIds.includes(agent.id))
  const canSend = !!activeConversation && participants.length > 0 && !isRunning && !!value.trim()
  const canResume = !!task && (task.status === 'stopped' || task.status === 'failed')
  const lastMessage = messages[messages.length - 1]
  const lastQuestion = [...messages].reverse().find((message) => message.sender_type === 'user')
  const followups = !isRunning && !submitting && !error && !canResume
    && lastMessage?.sender_type === 'agent' && lastMessage.message_type !== 'question' && lastQuestion
    ? followupDrafts(lastQuestion.content, lastMessage.metadata?.response_mode) : []

  useEffect(() => {
    const element = textareaRef.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`
  }, [value])

  const submit = () => {
    const text = value.trim()
    if (!text || !canSend || readOnly) return
    setValue('')
    void sendMessage(text)
  }

  if (readOnly) {
    return (
      <div className="shrink-0 border-t border-border/70 bg-card px-4 py-3 text-center text-[11px] leading-5 text-muted-foreground">
        {readOnlyHint ?? '本次课堂已结束，讨论记录为只读。'}
      </div>
    )
  }

  return (
    <div className="shrink-0 border-t border-border/70 bg-card px-3 pb-3 pt-2.5 sm:px-4">
      <div className="mx-auto w-full max-w-[720px]">
        {followups.length > 0 ? (
          <div className="mb-2 flex flex-wrap items-center gap-2" aria-label="可选的下一步">
            {followups.map((option) => (
              <button key={option.label} type="button"
                disabled={!!value.trim() || !activeConversation || participants.length === 0}
                onClick={() => { setValue(option.text); textareaRef.current?.focus() }}
                className="rounded-full border border-border px-3 py-1 text-xs text-muted-foreground hover:bg-muted disabled:opacity-40">
                {option.label}
              </button>
            ))}
            <span className="text-[10px] text-muted-foreground">点击填入，可修改后发送</span>
          </div>
        ) : null}
        {error ? (
          <div className="mb-2 flex items-start gap-2 rounded-md border border-danger/20 bg-danger/10 px-2.5 py-1.5 text-[11px] leading-5 text-danger">
            <CircleExclamationPoint className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span className="flex-1">{error}</span>
            <button
              type="button"
              onClick={clearError}
              className="shrink-0 rounded p-0.5 hover:bg-danger/10"
              aria-label="关闭错误提示"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        ) : null}

        <div className="mb-2 flex min-h-[22px] flex-wrap items-center gap-1.5">
          {activeConversation ? (
            participants.length > 0 ? (
              <>
                <span className="text-[11px] text-muted-foreground">本轮参与者</span>
                {participants.map((agent) => (
                  <span
                    key={agent.id}
                    className="inline-flex items-center gap-1 rounded-full border border-border bg-muted/50 py-0.5 pl-0.5 pr-2 text-[11px]"
                  >
                    <AgentAvatar agent={agent} size="xs" />
                    <span className="font-medium">{agent.name}</span>
                    <span className="text-muted-foreground">{agent.role_label}</span>
                  </span>
                ))}
              </>
            ) : (
              <span className="text-[11px] text-danger">至少选择 1 个 Agent 才能提交问题</span>
            )
          ) : (
            <span className="text-[11px] text-muted-foreground">
              {variant === 'discussion'
                ? '请先发起或选择一个讨论并选择参与者'
                : '请先新建课堂并选择参与者'}
            </span>
          )}
        </div>

        <div className="rounded-xl border border-input bg-card p-2 shadow-card transition-[border-color,box-shadow] focus-within:border-primary/40 focus-within:ring-4 focus-within:ring-primary/10">
          <textarea
            ref={textareaRef}
            value={value}
            rows={1}
            placeholder={
              activeConversation
                ? isRunning
                  ? '讨论进行中，可等待完成或停止生成…'
                  : '输入你的问题，Enter 发送，Shift + Enter 换行'
                : variant === 'discussion'
                  ? '请先发起或选择一个讨论'
                  : '请先新建课堂'
            }
            disabled={!activeConversation || isRunning}
            onChange={(event) => setValue(event.target.value)}
            onCompositionStart={() => {
              composingRef.current = true
            }}
            onCompositionEnd={() => {
              composingRef.current = false
            }}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.shiftKey) return
              if (composingRef.current || event.nativeEvent.isComposing) return
              event.preventDefault()
              submit()
            }}
            className="max-h-40 min-h-[44px] w-full resize-none bg-transparent px-1.5 py-1.5 text-[13px] leading-6 outline-none placeholder:text-muted-foreground/70 disabled:cursor-not-allowed"
          />

          <div className="flex items-center justify-end gap-2 pt-1">
            <div className="flex items-center gap-1.5">
              {canResume && !isRunning ? (
                <Button
                  variant="ghost"
                  size="xs"
                  onClick={() => void resumeGeneration()}
                  disabled={submitting}
                  title="从上次中断处继续执行"
                >
                  <RotateCcw className="h-3 w-3" />
                  继续生成
                </Button>
              ) : null}

              {isRunning ? (
                <Button
                  variant="outline"
                  size="sm"
                  className="border-warning/30 text-warning hover:bg-warning/10"
                  onClick={() => void stopGeneration()}
                >
                  <Square className="h-3 w-3 fill-current" />
                  停止生成
                </Button>
              ) : (
                <Button size="sm" onClick={submit} disabled={!canSend} title="发送问题">
                  <SendHorizontal className="h-3.5 w-3.5" />
                  发送
                </Button>
              )}
            </div>
          </div>
        </div>

        <div className="mt-1.5 flex justify-end text-[10px] text-muted-foreground/70">
          <span className="tabular-nums">{value.length}/8000</span>
        </div>
      </div>
    </div>
  )
}
