import test from 'node:test'
import assert from 'node:assert/strict'
import { messageSections, primaryAnswer, followupDrafts, hasPublicationFailure } from '../src/lib/answerPresentation.ts'

function message(id: string, sender_type = 'agent', message_type = 'response', task_id: string | null = 'task-A') {
  return { id, sender_type, message_type, task_id, content: id, conversation_id: 'synthetic', sender_agent_id: 'mia',
    receiver_agent_id: null, reply_to_message_id: null, metadata: {}, created_at: '2026-12-07' }
}

test('publication failures remain detectable when a later conclusion is selected', () => {
  const rows = [{ ...message('unverified'), metadata: { publication_check: { status: 'unverified' } } }, message('final','agent','conclusion')]
  assert.equal(primaryAnswer(rows)?.id,'final')
  assert.equal(hasPublicationFailure(rows),true)
  assert.equal(hasPublicationFailure([message('normal')]),false)
})

test('preserves every message without merging tasks or hiding system errors', () => {
  const original = [message('user','user'),message('draft'),message('challenge','agent','challenge'),message('final','agent','conclusion'),message('error','system'),message('other','agent','response','task-B')]
  const sections = messageSections(original)
  assert.equal(sections.length, 4)
  assert.deepEqual(sections.flatMap((s) => s.kind === 'message' ? [s.message] : s.messages), original)
  assert.equal(sections[2].kind, 'message')
})

test('selects integrated answer and retains a later clarification', () => {
  const rows = [message('draft'),message('final','agent','conclusion')]
  assert.equal(primaryAnswer(rows)?.id,'final')
  rows.push(message('ask','agent','question'))
  assert.equal(primaryAnswer(rows)?.id,'ask')
})

test('missing conclusion does not fabricate a completed answer', () => {
  assert.equal(primaryAnswer([message('handoff','agent','handoff')]),undefined)
  assert.equal(primaryAnswer([message('body')])?.id,'body')
})

test('null task messages remain directly visible', () => {
  assert.equal(messageSections([message('legacy','agent','response',null)])[0].kind,'message')
})

test('hints and no-answer limits persist into optional drafts', () => {
  const options = followupDrafts('只要提示，不要答案')
  assert.equal(options.length,1)
  assert.match(options[0].text,/仍不要最终答案/)
})

test('existing exercise followups do not request new problems', () => {
  const options = followupDrafts('核验已有练习')
  assert.equal(options.length,2)
  assert.ok(options.every((option) => /不另|不改写/.test(option.text)))
})

test('backend concise mode suppresses unsolicited followups for every simple category', () => {
  for (const question of ['winter是什么意思', '什么是导数？', '7是质数吗？', '如何复制文本？', '提取姓名']) {
    assert.deepEqual(followupDrafts(question, 'concise'), [])
  }
  assert.equal(followupDrafts('核验已有练习', 'standard').length, 2)
})
