// Local-only preview: no login, production data or model endpoint is used.
import React from 'react'
import { createRoot } from 'react-dom/client'
import { MessageList } from '../src/components/classroom/MessageList'
import { QuestionInput } from '../src/components/classroom/QuestionInput'
import { useClassroomStore } from '../src/store/classroom'
import type { AgentSummary, ChatMessage, ConversationSummary } from '../src/types/classroom'
import '../src/styles/index.css'

const agent = { id: 'mia', name: 'Mia', role: 'assistant', role_label: '课程助教', avatar: '/agents/mia.png', theme_color: '#2563eb', short_description: '', introduction: '', personality_tags: [], skills: [], runtime: { model: 'synthetic', temperature: 0, max_output_tokens: 100, max_context_tokens: 1000 }, tool_permissions: [] } satisfies AgentSummary
const conversation = { id: 'synthetic-preview', title: '合成展示验证', selected_agent_ids: ['mia'], status: 'active', created_at: '2026-12-07T11:00:00Z', updated_at: '2026-12-07T11:00:00Z', last_message: null } satisfies ConversationSummary
const message = (id: string, content: string, message_type = 'response', sender_type = 'agent'): ChatMessage => ({ id, content, message_type, sender_type, task_id: 'synthetic-task', conversation_id: conversation.id, sender_agent_id: sender_type === 'agent' ? 'mia' : null, receiver_agent_id: null, reply_to_message_id: null, metadata: {}, created_at: '2026-12-07T11:00:00Z' })
const messages = [message('user', '核验已有练习，不要另出题', 'question', 'user'),
  message('draft', '这是待核验的协作草稿，不应作为最终结论。'),
  message('correction', '纠正：内部实体标识不能称作课程代码。', 'challenge'),
  message('final', '**结论：两题条件需要分别核对。**\n\n第1题与第2题为独立情境；不能未经检验就声明共用函数。\n\n已撤回草稿中将内部标识称作课程代码的表述。\n\n来源：SYNTHETIC，仅用于展示验证。', 'conclusion')]
useClassroomStore.setState({ agents: [agent], selectedAgentIds: ['mia'], activeConversation: conversation, messages,
  messagesLoading: false, task: null, error: null, submitting: false })

createRoot(document.getElementById('root')!).render(<React.StrictMode>
  <main className="mx-auto flex h-screen max-w-4xl flex-col bg-card">
    <p className="border-b p-3 text-xs text-muted-foreground">展示验证 · 全部为合成内容 · 不调用模型</p>
    <MessageList onNewConversation={() => {}} /><QuestionInput />
  </main>
</React.StrictMode>)
