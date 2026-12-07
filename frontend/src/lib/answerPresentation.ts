import type { ChatMessage } from '../types/classroom'

export type MessageSection =
  | { kind: 'message'; key: string; message: ChatMessage }
  | { kind: 'collaboration'; key: string; messages: ChatMessage[] }

// Group only contiguous messages within the same task. Never fold user/system
// messages, merge different tasks, or delete the underlying conversation.
export function messageSections(messages: ChatMessage[]): MessageSection[] {
  const sections: MessageSection[] = []
  for (const message of messages) {
    const previous = sections[sections.length - 1]
    if (message.sender_type === 'agent' && message.task_id) {
      if (previous?.kind === 'collaboration' && previous.messages[0].task_id === message.task_id) {
        previous.messages.push(message)
      } else {
        sections.push({ kind: 'collaboration', key: message.id, messages: [message] })
      }
    } else {
      sections.push({ kind: 'message', key: message.id, message })
    }
  }
  return sections
}

export function primaryAnswer(messages: ChatMessage[]): ChatMessage | undefined {
  // A pending clarification must remain visible, even after an earlier answer.
  const last = messages[messages.length - 1]
  if (last?.message_type === 'question') return last
  return [...messages].reverse().find((m) => m.message_type === 'conclusion')
    ?? [...messages].reverse().find((m) => ['response', 'message'].includes(m.message_type))
}

export function hasPublicationFailure(messages: ChatMessage[]): boolean {
  return messages.some((message) => {
    const check = message.metadata?.publication_check
    return typeof check === 'object' && check !== null && 'status' in check && check.status === 'unverified'
  })
}

export function followupDrafts(question: string, responseMode?: unknown): { label: string; text: string }[] {
  if (responseMode === 'concise') return []
  // Standalone arithmetic needs no automatic invitation to expand the answer.
  if (/^[\s\d.+\-*/×÷=？?（）()]+$/.test(question) && /\d/.test(question)) return []
  if (/只.{0,5}提示|不要.{0,4}答案|不含答案/.test(question)) {
    return [{ label: '再给一步提示', text: '请针对刚才的问题再给一步提示，保留原题条件；仍不要最终答案或完整解法。' }]
  }
  if (/备课|教案|教学设计/.test(question)) {
    return [
      { label: '调整讲解难度', text: '请基于刚才的教学方案，给出更适合基础薄弱学生的讲解顺序；不编造本班学情。' },
      { label: '检查方案依据', text: '请检查刚才方案的依据，区分已有资料支持的内容与仍需教师确认的建议。' },
    ]
  }
  if (/练习|题目|作业|计算|核验|核对/.test(question)) {
    return [
      { label: '解释关键一步', text: '请针对刚才的原题解释最关键的一步，保持原始条件和先前的答案限制，不另生成新题。' },
      { label: '检查条件与依据', text: '请核对刚才回答的条件与依据，指出仍未确认的部分，不改写原题条件或另出新题。' },
    ]
  }
  return [
    { label: '换种方式理解', text: '请围绕刚才的问题换一种更直观、简短的解释，保留已有条件和限制。' },
    { label: '说明结论依据', text: '请简要说明刚才结论的依据，区分已有资料与通用解释，不补造来源。' },
  ]
}
