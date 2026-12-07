// Headless local synthetic UI checks using Edge CDP; no model calls.
import { writeFile } from 'node:fs/promises'
import assert from 'node:assert/strict'

const tabs = await (await fetch('http://127.0.0.1:9227/json')).json()
const tab = tabs.find((item) => item.type === 'page')
assert.ok(tab)
const socket = new WebSocket(tab.webSocketDebuggerUrl)
await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject })
const pending = new Map()
let nextId = 0
socket.onmessage = ({ data }) => {
  const message = JSON.parse(data)
  const waiter = pending.get(message.id)
  if (waiter) { pending.delete(message.id); message.error ? waiter.reject(message.error) : waiter.resolve(message.result) }
}
function call(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++nextId
    pending.set(id, { resolve, reject })
    socket.send(JSON.stringify({ id, method, params }))
  })
}
async function evaluate(expression) {
  const result = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails))
  return result.result.value
}
const errors = []
await call('Runtime.enable')
await call('Page.enable')
await call('Emulation.setDeviceMetricsOverride', { width: 1100, height: 900, deviceScaleFactor: 1, mobile: false })
await call('Page.navigate', { url: 'http://127.0.0.1:5187/tests/quality-sprint-preview.html' })
for (let i = 0; i < 60; i++) {
  if (await evaluate("document.querySelector('textarea') !== null")) break
  await new Promise((resolve) => setTimeout(resolve, 150))
}
try {
  const initial = await evaluate(`(() => {
    const details = document.querySelector('details');
    const text = document.body.innerText;
    return { collapsed: details !== null && !details.open,
      finalVisible: text.includes('结论：两题条件需要分别核对'),
      correctionVisible: text.includes('已撤回草稿'),
      draftHidden: !text.includes('这是待核验的协作草稿'),
      noticeVisible: text.includes('协作记录包含质疑或纠错'),
      followups: [...document.querySelectorAll('[aria-label="可选的下一步"] button')].map(b => b.innerText) };
  })()`)
  assert.ok(initial.collapsed && initial.finalVisible && initial.correctionVisible && initial.draftHidden && initial.noticeVisible)
  assert.equal(initial.followups.length, 2)
  await evaluate("document.querySelector('details').open = true")
  assert.ok(await evaluate("document.body.innerText.includes('这是待核验的协作草稿')"))
  await evaluate("document.querySelector('details').open = false; document.querySelector('[aria-label=\"可选的下一步\"] button').click()")
  await new Promise((resolve) => setTimeout(resolve, 100))
  const draft = await evaluate("document.querySelector('textarea').value")
  assert.match(draft, /原题/)
  assert.match(draft, /不另生成新题/)
  // Filling an optional draft must not publish another message.
  assert.equal(await evaluate("document.querySelectorAll('details').length"), 1)
  const desktop = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
  await writeFile('../backend/data/r6_eval/quality_sprint/ui-desktop.png', Buffer.from(desktop.data, 'base64'))
  await call('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true })
  const mobile = await evaluate('({width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth})')
  assert.ok(mobile.scrollWidth <= mobile.width, 'Mobile horizontal overflow')
  const screenshot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
  await writeFile('../backend/data/r6_eval/quality_sprint/ui-mobile.png', Buffer.from(screenshot.data, 'base64'))
  const report = { synthetic: true, model_calls: 0, checks: initial, draft, mobile,
    passed: ['integrated_answer_visible','drafts_initially_collapsed','correction_visible','history_expandable','optional_followup_fills_editable_draft','mobile_no_horizontal_overflow'] }
  await writeFile('../backend/data/r6_eval/quality_sprint/ui-checks.json', JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report))
} catch (error) {
  errors.push(String(error))
  throw error
} finally {
  socket.close()
}
