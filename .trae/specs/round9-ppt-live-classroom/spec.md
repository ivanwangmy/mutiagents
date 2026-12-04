# 第 9 轮：PPT 实时课堂上下文与可信多 Agent 讨论 - 产品需求文档

## Overview
- **Summary**：教师基于某门课程的某份 PPT 发起实时课堂；服务端权威维护当前页并通过 SSE 广播给全部参与者，学生端只读跟随；在课堂内发起的多 Agent 讨论，其上下文由服务端装配（当前页文本 + 跨页课件检索快照），Agent 发言中的页码引用必须经服务端校验，伪造引用不发布。
- **Purpose**：把第 8 轮的 PPT 资源与阅读器接入真实课堂，让多 Agent 讨论“看见”当前页与讲过的页，并通过服务端引用校验保证不编造出处。
- **Target Users**：教师（创建课堂、控场翻页、结束）、学生（口令加入、只读跟随、提问）。

## Goals
- 服务端权威 `current_slide_index` + SSE 实时同步，断线重连不丢翻页事件。
- 课堂讨论与当前课件页绑定，Agent 提示词上下文含当前页内容与跨页检索结果。
- 引用校验：Agent 引用的页号必须真实存在于当前页或检索快照，否则拒绝发布。
- 前端课堂会话页：左侧同步 PPT 阅读器（教师可控 / 学生只读），右侧讨论区。
- 可验证：pytest 自动化 + 真实 HTTP 双客户端 SSE + 浏览器同步，证据不伪造。

## Non-Goals
- 不修改 Alex / Mia / Ethan 的人格、模型配置与既有工具权限。
- 不做音视频、白板、投票、分组、课堂录像回放 UI。
- 不启用 pgvector；跨页检索沿用关键词 / BM25 风格（与现有 `knowledge_search` 一致）。
- 不引入新的强依赖（Redis 保持现有可选，不强制）。
- 不提交 Git，编写第 9 轮报告后停止，不启动第 10 轮。

## Background & Context
- 第 8 轮已完成 PPTX 上传 / 解析 / 渲染 / 阅读器；`Slide` 表已有 `slide_index`、`title`、`text_content`、`blocks`，可直接用于检索。
- 已有 `ClassroomSession` / `ClassroomParticipant` 模型，但缺少 `invite_code`、缺少与 `Conversation` 的关联；尚无课堂 API / 服务 / SSE。
- 已有对话级 SSE：`GET /api/conversations/{id}/events`，`events/broker.py`（进程内队列 + 可选 Redis），`task_events` 持久化 + `Last-Event-ID` 重放 —— 课堂同步可复用同一模式。
- 已有多 Agent 讨论引擎 `DiscussionRunner`（非固定轮流调度）；提示词在 `executor.build_chat_messages` 与 `DiscussionRunner._request_messages` 装配。
- `Conversation` 已有 `course_id`，但无 `classroom_session_id`。
- 前端 `ClassroomLayout` 与 `PresentationReaderPage` 是独立路由；课堂 store 已消费对话 SSE 并渲染多 Agent 消息。

## Functional Requirements
- **FR-1**：教师可为课程创建实时课堂会话，选定一份已解析的课件；生成 `invite_code`，状态置 `active`，教师本人以 `role=teacher` 加入参与者。
- **FR-2**：用户可用 `invite_code` 加入课堂；课程成员可直接加入；非课程成员仅凭有效邀请码加入，无码或错码被拒。
- **FR-3**：服务端权威维护 `current_slide_index`（1 基）。教师调用翻页接口更新并广播 `slide_change`；学生端只读跟随，不能翻页。
- **FR-4**：课堂 SSE 端点广播 `slide_change` / `participant_joined` / `participant_left` / `session_ended`，支持 `Last-Event-ID` 重连补拉与鉴权。
- **FR-5**：一个课堂会话绑定一个讨论 `Conversation`（`classroom_session_id` 关联）；在会话内发送消息即触发多 Agent 讨论。
- **FR-6**：讨论运行时，服务端装配 `ClassroomContext`：当前页（标题 / 文本 / blocks）+ 跨页课件检索快照（整个课件 Top-K 匹配页，每页标注 `[pN]`）。
- **FR-7**：`ClassroomContext` 注入到单 Agent `executor` 与多 Agent `DiscussionRunner` 的提示词。
- **FR-8**：引用校验：解析 Agent 发言中的 `[pN]`；`N` 必须存在于检索快照或等于当前页，否则该消息不发布，并发出 `citation_rejected` 事件。
- **FR-9**：教师可结束会话，状态置 `ended`，广播 `session_ended`，参与者标记离开。
- **FR-10**：权限矩阵：创建 / 翻页 / 结束仅教师；加入需成员或邀请码；详情 / SSE 仅参与者；非参与者 403 / 404；匿名 401。
- **FR-11**：前端课堂会话页：左侧同步 PPT 阅读器（教师可控、学生只读跟随），右侧讨论区；课程详情页提供教师“开始实时课堂”与学生“加入课堂 / 输入口令”入口。

## Non-Functional Requirements
- **NFR-1**：同进程内 SSE 广播延迟 < 2s；心跳保活，连接异常可被前端感知。
- **NFR-2**：断线重连通过 `Last-Event-ID` 从 `classroom_events` 补拉，翻页事件不丢失、不乱序。
- **NFR-3**：检索快照在任务开始时一次性固定并持久化到任务记录，引用校验基于同一快照，不可被重跑结果篡改。
- **NFR-4**：现有全部测试保持通过；后端 `pytest` 全量通过；前端 `npm run build` 与 `npm run lint` 通过。
- **NFR-5**：`alembic current` 为新迁移 head，`alembic check` 无新增迁移操作。

## Constraints
- **Technical**：FastAPI + SQLAlchemy 2 AsyncSession + Alembic + PostgreSQL；复用现有 `event_broker` 模式；不强制 Redis；不启用 pgvector；`current_slide_index` 与 `Slide.slide_index` 保持 1 基一致。
- **Business**：不触碰 Agent 人格；若使用程序生成验收材料需在报告中如实标注。
- **Dependencies**：依赖第 8 轮 PPT 能力（`presentations` / `slides` / 渲染就绪）；复用现有 `DiscussionRunner` / `executor` / `broker` / 课堂 store。

## Assumptions（待用户确认，如无异议按此实现）
- **A1**：一个 `classroom_session` 绑定一个 `conversation`（1:1），会话内讨论区即该对话。
- **A2**：引用校验失败时，直接拒绝发布该条消息并发出 `citation_rejected` 事件（信任优先），不降级为“未验证”标记。
- **A3**：前端新开 `/courses/:courseId/sessions/:sessionId` 课堂会话页（阅读器 + 讨论同屏），复用现有阅读器与讨论组件，不重写现有独立阅读器页。
- **A4**：会话内提问默认触发 Alex / Mia / Ethan 三 Agent 讨论（与现有课堂默认一致）。
- **A5**：跨页检索范围为整个课件的所有 `Slide`，Top-K（默认 5）关键词 / BM25 匹配。

## Acceptance Criteria

### AC-1：教师创建课堂会话
- **Type**：`rule`
- **Given**：教师拥有课程，且课件已解析就绪
- **When**：`POST /api/courses/{course_id}/classroom-sessions`（body 含 `presentation_id`）
- **Then**：返回 201，含 `invite_code`、`status=active`、`current_slide_index=1`；存在 `role=teacher` 的参与者记录
- **Pass Condition**：HTTP 201 且字段齐全，DB 中会话与参与者行存在
- **Evidence**：`pytest` 用例 + 真实 HTTP 调用

### AC-2：加入课堂的权限边界
- **Type**：`rule`
- **Given**：存在活跃会话与邀请码
- **When**：课程成员凭码加入 / 课程成员无码加入 / 非成员凭有效码加入 / 非成员无码加入 / 错码加入
- **Then**：分别为 200 / 200 / 200 / 403 / 404
- **Pass Condition**：五种角色与码组合返回预期状态码，加入者落参与者表
- **Evidence**：`pytest` 权限矩阵

### AC-3：翻页权威与广播
- **Type**：`rule`
- **Given**：活跃会话，至少两个 SSE 订阅者
- **When**：教师 `POST /api/classroom-sessions/{id}/slide` `{"slide_index": 3}`
- **Then**：会话 `current_slide_index` 持久化为 3，写入一条 `classroom_events`（`event_type=slide_change`），所有订阅者收到 `slide_change` 且 `slide_index=3`；学生调用该接口返回 403；越界页码返回 422 / 400
- **Pass Condition**：DB 状态、事件落库、双客户端接收三者一致
- **Evidence**：`pytest` + 真实 HTTP 双客户端 SSE

### AC-4：SSE 断线重连不丢事件
- **Type**：`rule`
- **Given**：已产生若干课堂事件后客户端断开
- **When**：客户端以 `Last-Event-ID=<最后已收 id>` 重连
- **Then**：服务端从 `classroom_events` 按 id 顺序补拉缺失事件，随后继续推送实时事件，无重复无遗漏
- **Pass Condition**：重放事件集合与缺失集合相等，顺序正确
- **Evidence**：`pytest` / 真实 HTTP

### AC-5：会话讨论绑定
- **Type**：`rule`
- **Given**：活跃会话尚无对话
- **When**：参与者在会话内发送第一条消息
- **Then**：创建 / 关联一个 `Conversation`（`classroom_session_id` 指向该会话），任务参与 Agent 默认含 alex / mia / ethan，讨论按现有引擎运行
- **Pass Condition**：`Conversation.classroom_session_id` 正确关联，任务创建成功
- **Evidence**：`pytest` + 真实 HTTP

### AC-6：课堂上下文装配
- **Type**：`rule`
- **Given**：会话停在第 N 页，课件有若干页文本
- **When**：调用上下文装配（任务开始时）
- **Then**：返回当前页的 `title` / `text_content` / `blocks`，以及跨页检索快照列表；快照中每个条目标注 `[pK]`，`K` 是 1..slide_count 内的真实页号
- **Pass Condition**：当前页字段非空且与 DB 一致；快照页号全部合法
- **Evidence**：`pytest` 单元测试

### AC-7：上下文注入提示词
- **Type**：`rule`
- **Given**：对话关联了课堂会话
- **When**：`executor` 或 `DiscussionRunner` 装配提示词
- **Then**：提示词文本中包含当前页内容与 `[pK]` 检索列表；未关联会话的对话提示词不含该块
- **Pass Condition**：装配后的 prompt 字符串包含预期上下文片段
- **Evidence**：`pytest` 单元测试（不发起真实 LLM 调用）

### AC-8：引用校验判定
- **Type**：`rule`
- **Given**：检索快照含页 `[2, 5]`，当前页为 3
- **When**：校验 `"详见 [p2]"`、`"详见 [p9]"`、无引用文本
- **Then**：分别为通过、拒绝、通过；拒绝原因标注为 `page_not_in_snapshot`
- **Pass Condition**：三种输入返回预期 (ok / rejected) 与原因
- **Evidence**：`pytest` 单元测试

### AC-9：伪造引用不发布
- **Type**：`rule`
- **Given**：某 Agent 发言内容引用了 `[p9]`，而 9 不在快照也非当前页
- **When**：消息进入发布路径
- **Then**：该消息不写入 `messages` 表；发出 `citation_rejected` 事件，payload 含 `attempted_citations` 与 `available_pages`
- **Pass Condition**：DB 无该消息，事件存在且字段正确
- **Evidence**：`pytest`（针对发布门控）

### AC-10：结束会话
- **Type**：`rule`
- **Given**：活跃会话
- **When**：教师 `POST /api/classroom-sessions/{id}/end`
- **Then**：会话 `status=ended`、`ended_at` 非空，广播 `session_ended`，参与者被标记离开；非教师调用返回 403
- **Pass Condition**：状态字段与事件符合预期
- **Evidence**：`pytest`

### AC-11：权限边界全覆盖
- **Type**：`rule`
- **Given**：各类身份（匿名 / 非参与者教师 / 管理员 / 他课学生）
- **When**：访问详情 / SSE / 翻页 / 结束
- **Then**：匿名 401；非参与者详情 404 或 403；管理员不能操控他人课堂；越权翻页 / 结束 403
- **Pass Condition**：身份 × 操作矩阵全部返回预期状态码
- **Evidence**：`pytest` 权限矩阵

### AC-12：前端同步体验
- **Type**：`rubric`
- **Dimension**：教师翻页后学生端的同步及时性与方向一致性
- **Scale**：1-5
- **Anchors**：1 = 不同步或页码方向错误；3 = 同步但延迟 > 3s 或缩略图未高亮；5 = < 2s 同步、页码与缩略图高亮一致、学生端无翻页控件
- **Pass Threshold**：>= 4
- **Evidence**：浏览器双端验证 + HTTP SSE 时间戳

### AC-13：课堂上下文质量
- **Type**：`rubric`
- **Dimension**：多 Agent 讨论是否基于当前页与检索页而非幻觉
- **Scale**：1-5
- **Anchors**：1 = 明显编造页码 / 内容；3 = 部分基于当前页但未利用跨页检索；5 = 准确引用当前页与检索页，引用全部通过校验，无伪造
- **Pass Threshold**：>= 4
- **Evidence**：真实 LLM 运行的消息与 `citation_rejected` 日志

### AC-14：回归与构建
- **Type**：`rule`
- **Given**：本轮改动完成
- **When**：运行 `pytest tests -q`、`alembic check`、前端 `npm run build` 与 `npm run lint`
- **Then**：全量测试通过且不少于上轮基线（213 passed, 1 skipped），`alembic check` 无新增操作，前端构建与 lint 无 error
- **Pass Condition**：三项命令退出码 0 且测试数不退化
- **Evidence**：命令输出

## Open Questions
- [ ] **A1–A5** 默认假设是否同意？如有不同意见请指出对应项。
