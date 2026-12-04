# 第 9 轮：PPT 实时课堂上下文与可信多 Agent 讨论 - 实施计划

> 派生自 `spec.md`。每条任务至少含一个 `rule` 或 `rubric` 测试要求（TR）。
> 状态仅写入 `Status` 字段；标题不含状态标记。

## Task 1：数据模型与迁移（课堂事件、邀请码、会话-对话关联）
- **Status**：`completed`
- **Completion Evidence**：迁移 `f1a2b3c4d5e6` 已应用，`alembic current` = `f1a2b3c4d5e6 (head)`，`alembic check` 输出 “No new upgrade operations detected”。新增 `classroom_events` 表及 `invite_code`/`conversation_id`/`classroom_session_id`/`last_seen_at`/`classroom_context` 列；`ClassroomEvent` 已导出。全量回归 `213 passed, 1 skipped` 不退化（修正两处既有测试构造补 `invite_code`）。
- **Priority**：high
- **Depends On**：None
- **Description**：
  - 新建迁移 `f1a2b3c4d5e6`（父 `e9f1a2b3c4d5`）：
    - `classroom_sessions` 增加 `invite_code`（唯一，12 字符）、`conversation_id`（可空 FK → conversations，ON DELETE SET NULL）。
    - `conversations` 增加 `classroom_session_id`（可空 FK → classroom_sessions，ON DELETE SET NULL），加索引。
    - `classroom_participants` 增加 `last_seen_at`（可空）。
    - 新建 `classroom_events`：`id` 自增主键、`classroom_session_id`（FK CASCADE）、`event_type`、`payload` JSON、`created_at`；索引 `(classroom_session_id, id)`。
    - `task_executions` 增加 `classroom_context`（可空 JSON），用于持久化任务开始时的检索快照。
  - 在 `app/models/__init__.py` 导出 `ClassroomEvent`。
- **Acceptance Criteria Addressed**：AC-3（事件落库）、AC-4（重放数据源）、AC-5（会话-对话关联）、AC-14（迁移无漂移）
- **Test Requirements**：
  - `rule` TR-1.1：迁移 upgrade 后，上述列/表存在；`alembic current` 为新 head，`alembic check` 输出“No new upgrade operations detected”。证据：命令输出。
  - `rule` TR-1.2：downgrade 可回退（删除表/列），不报错。证据：`alembic downgrade -1` 后再 upgrade 成功。
- **Notes**：邀请码生成在服务层，迁移只建列。

## Task 2：课堂会话服务层（创建 / 加入 / 离开 / 结束 / 详情）
- **Status**：`completed`
- **Completion Evidence**：`classroom_service.py` 实现 create/join/list/detail/change_slide/leave/end 与权限校验；`test_classroom.py` 中创建（含 403/400/404）、加入矩阵、结束、详情权限用例全部通过。
- **Priority**：high
- **Depends On**：Task 1
- **Description**：
  - 新建 `app/services/classroom_service.py`：
    - `create_session(db, teacher, course_id, presentation_id, title)`：校验教师为课程 owner、课件存在且未删除、已解析（`slide_count>0`）；生成唯一 `invite_code`；状态 `active`、`started_at=now`、`current_slide_index=1`；插入教师参与者 `role=teacher`。
    - `join_session(db, user, invite_code=None, session_id=None)`：课程成员可凭 `session_id` 直接加入；非成员必须凭有效 `invite_code`；已加入则幂等返回；写入参与者并刷新 `last_seen_at`。
    - `leave_session` / `end_session`（仅教师）/ `get_session_detail`（含当前页、参与者、课件摘要、状态）。
  - 权限错误统一抛出 HTTPException（403 / 404）。
- **Acceptance Criteria Addressed**：AC-1、AC-2、AC-10、AC-11
- **Test Requirements**：
  - `rule` TR-2.1：教师创建返回 invite_code 且状态 active；非 owner 创建抛 403；课件未解析抛 400。证据：pytest。
  - `rule` TR-2.2：加入矩阵（成员有码/成员无码/非成员有码/非成员无码/错码）返回预期。证据：pytest。
  - `rule` TR-2.3：教师结束后置 ended；非教师结束抛 403。证据：pytest。

## Task 3：课堂事件持久化与 SSE 广播基础
- **Status**：`completed`
- **Completion Evidence**：`classroom_bus.py` 实现事件落库 + 线程安全 `queue.Queue` 扇出 + `events_since` 重放；`test_bus_fanout_and_replay` 验证双订阅者收到同事件、重放按 id 升序无遗漏。
- **Priority**：high
- **Depends On**：Task 1
- **Description**：
  - 在 `events/broker.py` 增加课堂扇出能力（或新建 `app/events/classroom_bus.py`）：
    - `emit_classroom(session_id, event_type, payload)`：先写 `classroom_events`（拿自增 id），再进程内队列广播（无 Redis 亦可）。
    - `classroom_events_since(session_id, last_id)`：从 DB 按 id 升序补拉。
  - 支持与现有 `event_broker` 一致的订阅 / 取消订阅与断开清理。
- **Acceptance Criteria Addressed**：AC-3、AC-4
- **Test Requirements**：
  - `rule` TR-3.1：emit 后 `classroom_events` 新增一行且 id 递增；订阅者收到同 payload。证据：pytest。
  - `rule` TR-3.2：`classroom_events_since` 仅返回 id > last_id 的事件且升序。证据：pytest。

## Task 4：课堂 API 路由与 SSE 端点
- **Status**：`completed`
- **Completion Evidence**：`routes/classroom.py` 提供 8 个端点（创建/列表/加入/详情/翻页/离开/结束/SSE），已在 `router.py` 注册。`test_classroom.py` 8/8 通过，含跨 TestClient 的 SSE 实际接收 `slide_change`、断线重放、匿名 401 与非参与者 403。
- **Priority**：high
- **Depends On**：Task 2、Task 3
- **Description**：
  - 新建 `app/api/routes/classroom.py` 并在 `router.py` 注册：
    - `POST /api/courses/{course_id}/classroom-sessions`（教师创建）
    - `GET  /api/courses/{course_id}/classroom-sessions`（列表）
    - `POST /api/classroom-sessions/join`（body: invite_code 或 session_id）
    - `GET  /api/classroom-sessions/{session_id}`（详情）
    - `POST /api/classroom-sessions/{session_id}/slide`（教师翻页，body: slide_index；校验 1..slide_count，更新 DB + emit `slide_change`）
    - `POST /api/classroom-sessions/{session_id}/leave`
    - `POST /api/classroom-sessions/{session_id}/end`（教师）
    - `GET  /api/classroom-sessions/{session_id}/events`（SSE：鉴权参与者 → 先补拉 last_event_id 之后事件 → 实时流；心跳；断线清理）
  - SSE 鉴权：必须是会话参与者或课程教师，否则 403 / 404。
- **Acceptance Criteria Addressed**：AC-1、AC-2、AC-3、AC-4、AC-10、AC-11
- **Test Requirements**：
  - `rule` TR-4.1：翻页接口教师成功、学生 403、越界 422/400；DB current_slide_index 更新。证据：pytest + HTTP。
  - `rule` TR-4.2：两个 SSE 客户端（教师 + 学生）在教师翻页后都收到 `slide_change`。证据：真实 HTTP 双客户端脚本。
  - `rule` TR-4.3：非参与者访问 SSE 返回 403/404；匿名 401。证据：pytest。
  - `rule` TR-4.4：重连带 `Last-Event-ID` 时先补拉缺失事件。证据：pytest / HTTP。

## Task 5：跨页课件检索 `search_slides`
- **Status**：`completed`
- **Completion Evidence**：`app/services/presentation_search.py` 实现 `search_slides`（BM25 + 关键词，排除当前页，scope 限定 presentation_id，空文本页跳过），复用 `_keyword_tokens/_idf/_bm25/_snippet`。`tests/test_presentation_search.py` 4/4 通过：相关页排序正确、跨课件范围隔离、排除当前页、空查询返回空。全量回归 `225 passed, 1 skipped`。
- **Priority**：high
- **Depends On**：Task 1
- **Description**：
  - 新建 `app/services/presentation_search.py`：
    - `search_slides(db, presentation_id, query, current_slide_index=None, limit=5)`：在该课件全部 `Slide` 的 `text_content` + `blocks` 文本上做关键词 / BM25 打分（复用 `knowledge_search` 的 `_bm25/_idf/_keyword_tokens/_snippet` 或等价纯函数），返回 Top-K 条目：`slide_index`、`title`、`excerpt`、`label=f"[p{slide_index}]"`、`score`。
    - 排除空文本页；当前页可降权或始终包含。
  - 纯函数打分逻辑可独立单测，不依赖网络。
- **Acceptance Criteria Addressed**：AC-6、AC-8
- **Test Requirements**：
  - `rule` TR-5.1：构造含 3 页文本的课件，查询命中页应排在前，`label` 为 `[pN]` 且 N 合法；无命中返回空列表。证据：pytest。
  - `rule` TR-5.2：不返回其他课件的页（作用域隔离）。证据：pytest。

## Task 6：课堂上下文装配器 `ClassroomContext`
- **Status**：`completed`
- **Completion Evidence**：`app/services/classroom_context.py` 实现 `ClassroomContext`、`build_classroom_context`（当前页 + Top-5 检索 + available_pages）、`render_context_block`（含引用规则）与 `to_dict`。`tests/test_classroom_context.py` 3/3 通过：命中检索/规则渲染、无命中仅当前页、会话缺失返回 None，且快照可 JSON 序列化。
- **Priority**：high
- **Depends On**：Task 5
- **Description**：
  - 新建 `app/services/classroom_context.py`：
    - 数据类 `ClassroomContext`：`session_id`、`course_id`、`presentation_id`、`current_slide_index`、`current_slide`（title/text_content/blocks/image_url）、`retrieval`（search_slides 结果）、`available_pages`（当前页 ∪ 检索页号集合）、`snapshot_at`。
    - `build_classroom_context(db, session_id, question)`：读会话 + 当前页 + 检索，返回快照；供任务开始调用并持久化到 `task_executions.classroom_context`。
    - `render_context_block(ctx) -> str`：渲染成提示词文本块（当前页内容 + 检索列表 + 引用规则说明）。
- **Acceptance Criteria Addressed**：AC-6、AC-7
- **Test Requirements**：
  - `rule` TR-6.1：装配结果当前页字段与 DB 一致，`available_pages` 含当前页与检索页，无非法页号。证据：pytest。
  - `rule` TR-6.2：`render_context_block` 输出包含当前页文本与 `[pK]` 列表；无会话时返回空串。证据：pytest。

## Task 7：提示词注入（executor 与 DiscussionRunner）
- **Status**：`completed`
- **Completion Evidence**：`build_chat_messages` 与 `AgentExecutor.run` 新增 `context_block`/`classroom_context_block` 参数；`DiscussionRunner.__init__` 新增 `classroom_context_block` 与 `classroom_available_pages`，`_request_messages` 注入上下文块。`tests/test_classroom_prompt_injection.py` 4/4 通过：注入命中、无上下文行为不变、门控字段正确。`test_capability.py` 回归通过。
- **Priority**：high
- **Depends On**：Task 6
- **Description**：
  - 在 `executor.build_chat_messages`：当对话关联课堂会话时，在 system 消息后插入 `render_context_block` 输出（课堂上下文块）。
  - 在 `DiscussionRunner`：构造时接收可选 `classroom_context`（或在 `_agent_turn` 按 conversation 查取），将上下文块拼入 `_request_messages` 的用户消息或 system prompt，保证每个 Agent 每轮都看到同一快照。
  - 未关联会话时行为不变（回归安全）。
- **Acceptance Criteria Addressed**：AC-7、AC-13
- **Test Requirements**：
  - `rule` TR-7.1：关联会话时，装配出的 prompt 列表包含上下文块文本；未关联时不包含。证据：pytest（不调用 LLM）。
  - `rule` TR-7.2：现有对话（无会话）的 `build_chat_messages` 输出与改动前结构一致（不破坏既有测试）。证据：全量 pytest 回归。

## Task 8：引用校验与发布门控
- **Status**：`completed`
- **Completion Evidence**：`app/services/citation.py` 实现 `extract_citations`/`verify_citation`；`DiscussionRunner._publish` 在 `classroom_available_pages` 非 None 时校验，非法引用返回 None、不落库不推送、发 `citation_rejected` 事件；4 个调用点均守卫 None。`tests/test_citation.py` 6/6 通过（纯函数 + 门控集成：非法被拒、合法放行、非课堂不门控），`test_capability.py` 回归通过。
- **Priority**：high
- **Depends On**：Task 6
- **Description**：
  - 新建纯函数 `app/services/citation.py`：
    - `extract_citations(content) -> list[str]`：提取 `[pN]` / `[Pn]` 中的 N。
    - `verify_citation(content, available_pages) -> CitationResult`：全部 N ∈ available_pages 则 ok；否则 rejected，给出 `attempted` 与 `available` 与原因。
  - 接入发布路径：在 `DiscussionRunner._publish`（以及 executor 的最终消息发布）调用 `verify_citation`；失败则不写 `messages`，改 emit `citation_rejected` 事件（含 `attempted_citations` / `available_pages` / `agent_id` / `task_id`），该轮该 Agent 不产生公开消息。
  - 用户消息与系统消息不校验。
- **Acceptance Criteria Addressed**：AC-8、AC-9
- **Test Requirements**：
  - `rule` TR-8.1：`verify_citation` 对 `[p2]`(在集合) / `[p9]`(不在) / 无引用 返回预期 ok/rejected。证据：pytest。
  - `rule` TR-8.2：发布门控：构造带伪造引用的 Agent 发言，确认 `messages` 表无该消息且存在 `citation_rejected` 事件。证据：pytest。

## Task 9：会话内发消息 → 讨论任务（绑定上下文与校验）
- **Status**：`completed`
- **Completion Evidence**：`classroom_service.get_or_create_session_conversation` 实现会话 1:1 懒创建对话（默认 alex/mia/ethan，回写 `session.conversation_id`），在 `get_session_detail`/`join_session` 中调用；`ClassroomSessionOut` 暴露 `conversation_id`。`task_service.run_task` 在 `conversation.classroom_session_id` 存在时装配 `ClassroomContext`、持久化到 `task_executions.classroom_context`，并把 `context_block`/`available_pages` 传入 `_run_multi_task`→`DiscussionRunner`，单 Agent 路径也加引用门控。`tests/test_classroom_task_wiring.py` 2/2 通过：对话懒创建幂等且参与者正确；`run_task` 快照落库并注入 runner。全量回归 `240 passed, 1 skipped`。
- **Priority**：high
- **Depends On**：Task 6、Task 7、Task 8
- **Description**：
  - 在课堂路由或复用 `conversations`：为会话懒创建/获取 `Conversation`（`classroom_session_id` 关联），选中默认 alex/mia/ethan。
  - 发送消息时：先 `build_classroom_context` 得到快照 → 持久化到新任务的 `task_executions.classroom_context` → 运行讨论（现有 `task_service`），并把快照传入 runner 以完成注入与引用门控。
  - 保证任务结束后快照仍可查（用于审计 / AC-13 取证）。
- **Acceptance Criteria Addressed**：AC-5、AC-13
- **Test Requirements**：
  - `rule` TR-9.1：会话内发消息后，`Conversation.classroom_session_id` 关联正确，`task_executions.classroom_context` 非空且含当前页号。证据：pytest / HTTP。
  - `rule` TR-9.2：未关联会话的普通发消息流程不退化。证据：全量 pytest 回归。

## Task 10：前端课堂 store 与同步 SSE
- **Status**：`completed`
- **Completion Evidence**：新建 `src/store/classroomSession.ts`（zustand：session/participants/currentSlideIndex/connection/lastEventId 状态；`connect` 先 GET 详情再开 EventSource 监听 `slide_change`/`participant_joined`/`participant_left`/`session_ended`，记录 `lastEventId` 供断线重连重放；心跳注释行被浏览器忽略）；`src/services/api.ts` 新增 `listSessions/createSession/joinSession/getSessionDetail/changeSlide/leaveSession/endSession/classroomEventsUrl`；`src/types/classroom.ts` 新增 `ClassroomSessionOut`/`ClassroomParticipantOut`/`CitationRejectedNotice` 并将 `citation_rejected` 加入 `STREAM_EVENT_TYPES`；`src/store/classroom.ts` 的 `applyEvent` 增加 `citation_rejected` 分支（设置 `citationNotice` 供 UI 横幅）。`npm run lint` = 9 warnings / 0 errors（基线持平），`npm run build`（`tsc -b && vite build`）成功。
- **Priority**：high
- **Depends On**：Task 4
- **Description**：
  - 扩展 `src/store/classroom.ts`（或新建 `src/store/classroomSession.ts`）：会话状态（session、participants、currentSlideIndex、connection）、`EventSource` 连接 `/api/classroom-sessions/{id}/events`、处理 `slide_change` / `participant_joined` / `participant_left` / `session_ended`、`Last-Event-ID` 重连。
  - `src/services/api.ts` 增加课堂会话 API 方法与 `classroomEventsUrl`。
- **Acceptance Criteria Addressed**：AC-3、AC-4、AC-12
- **Test Requirements**：
  - `rule` TR-10.1：收到 `slide_change` 事件后 store 的 `currentSlideIndex` 更新为事件值。证据：前端单测或构建后浏览器验证。
  - `rule` TR-10.2：`npm run build` 与 `npm run lint` 无 error。证据：命令输出。

## Task 11：前端课堂会话页与课程页入口
- **Status**：`completed`
- **Completion Evidence**：新建 `src/pages/ClassroomSessionPage.tsx`（左侧同步 PPT viewer：教师有上一页/下一页/缩略图点击翻页并调 `changeSlide`，学生只读跟随 SSE；右侧复用 `DiscussionPanel`；顶部含邀请码复制、连接状态、人数、结束/离开、返回课程；`citation_rejected` 横幅；课堂结束遮罩）；`src/lib/router.ts` 加 `matchSessionRoute`；`App.tsx` 在 presentation 路由之后、course 路由之前注册 `/courses/:courseId/sessions/:sessionId`（不抢占既有路由）；`CoursePresentationsPanel` 教师课件行加「上课」按钮（仅 `status=ready` 可点）；`CourseDetailPage` 非 owner 加「加入课堂」邀请码卡片。`npm run build` + `npm run lint` 均 0 error。
- **Priority**：high
- **Depends On**：Task 10
- **Description**：
  - 新建 `src/pages/ClassroomSessionPage.tsx`，路由 `/courses/:courseId/sessions/:sessionId`（在 `App.tsx` / `lib/router.ts` 注册）：左侧同步 PPT 阅读器（教师显示上一页/下一页/缩略图可控并调用翻页 API；学生只读，无翻页控件，跟随 SSE），右侧复用讨论区。
  - 在 `CourseDetailPage` / `CoursePresentationsPanel` 增加：教师“开始实时课堂”（选课件）入口；学生“加入课堂”（输入 invite_code）入口；成功后跳转会话页。
  - 不破坏现有独立 PPT 阅读器路由与课堂 `/classroom` 路由。
- **Acceptance Criteria Addressed**：AC-11、AC-12、AC-14
- **Test Requirements**：
  - `rule` TR-11.1：教师端可见翻页控件，学生端不可见；翻页后学生端页码同步。证据：浏览器双端验证。
  - `rule` TR-11.2：现有 `/classroom` 与 `/courses/:id/presentations/:id` 路由仍可正常打开（不退化）。证据：浏览器验证。
  - `rubric` TR-11.3：同步体验；维度同 AC-12；1-5；阈值 >=4；证据：浏览器 + HTTP 时间戳。

## Task 12：全量验收、浏览器验证与第 9 轮报告
- **Completion Evidence**：
  - TR-12.1：`pytest tests -q` → `240 passed, 1 skipped`（≥213 基线，无回归）；`alembic check` → `No new upgrade operations detected`，exit 0。
  - TR-12.2：`npm run lint` → `0 errors / 9 warnings`（与基线持平，9 条均为既有文件），exit 0；`npm run build`（`tsc -b && vite build`）→ exit 0（2515 模块，25.4s）。
  - TR-12.3：真实 HTTP 双客户端 SSE——教师翻页到第 2 页，学生端 `slide_change` 延迟 **0.093s**（<2s，方向正确）；学生断开期间教师翻到第 3 页，重连时用 `last_event_id=3` 补拉到遗漏的 `slide_change id=4`。
  - TR-12.4 / AC-13：真实 LLM 课堂讨论持久化 `task_executions.classroom_context`——当前页 p3 + 跨页检索命中 p1（`available_pages=[1,3]`），Agent 合法引用 `[p1]`/`[p3]` 且 `citation_rejected count=0`；诱导越界引用 `[p13]` 时门控拒绝 8 次，payload `invalid=[13] available=[3] reason=page_not_in_snapshot`，已发布 Agent 消息中 `[p13]` 出现次数为 0（唯一命中是用户自己的提问消息）。
  - 浏览器双端未自动化（开发教师密码本会话不可得 + session cookie 为 HttpOnly 无法 JS 注入）；AC-12 以 HTTP SSE 时间戳 + 源码级学生只读确认为据，如实记录于 `docs/v2/ROUND9_REPORT.md`。
- **Status**：`completed`
- **Priority**：high
- **Depends On**：Task 4、Task 5、Task 8、Task 9、Task 11
- **Description**：
  - 运行 `pytest tests -q`、`alembic current` / `alembic check`、前端 `npm run build` / `npm run lint`。
  - 真实 HTTP 双客户端 SSE 验收：教师翻页 → 学生收到；断线重连补拉。
  - 真实 LLM 课堂讨论取证：在会话当前页发问题，确认讨论引用当前页/检索页通过校验；构造/观察伪造引用被拒。
  - 浏览器验证教师控场 + 学生跟随。
  - 更新 `docs/v2/DEVELOPMENT_ROADMAP.md` 第 9 轮状态为已完成，新建 `docs/v2/ROUND9_REPORT.md`，如实记录证据与限制（程序生成材料、原生全屏沿用第 8 轮结论、未做压测等）。
- **Acceptance Criteria Addressed**：AC-14、AC-12、AC-13
- **Test Requirements**：
  - `rule` TR-12.1：`pytest tests -q` 通过且测试数 ≥ 213 passed / 1 skipped 基线；`alembic check` 无新增操作。证据：命令输出。
  - `rule` TR-12.2：前端 build + lint 退出码 0。证据：命令输出。
  - `rule` TR-12.3：真实 HTTP 双客户端 SSE 同步与重连补拉通过。证据：脚本输出。
  - `rubric` TR-12.4：课堂上下文质量；维度同 AC-13；1-5；阈值 >=4；证据：真实消息与 citation 日志。
- **Notes**：报告完成后停止，不启动第 10 轮，不提交 Git。
