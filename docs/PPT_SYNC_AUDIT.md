# PPT 实时协同能力审计（PPT_SYNC_AUDIT）

审计时间：2026-12-02
审计范围：课堂翻页、SSE 事件、Agent 上下文注入、课堂权限、PPT 阅读器
审计方式：阅读真实代码（后端 `app/services/classroom_service.py`、`app/services/classroom_context.py`、`app/services/task_service.py`、`app/events/classroom_bus.py`、`app/api/routes/classroom.py`、`app/models/*`；前端 `store/classroomSession.ts`、`pages/ClassroomSessionPage.tsx`）。未运行任何修改。

---

## 1. 已有功能（已核实）

### 1.1 课堂共享页码

- `classroom_sessions.current_slide_index`（Integer，默认 1，约束 >= 1）保存课堂唯一共享页码。
- 创建课堂时固定为 1（`classroom_service.create_session`）。
- 翻转接口 `POST /api/classroom-sessions/{session_id}/slide` 仅允许课堂教师（`_is_teacher_controller`：教师参与者未离开，或 `session.teacher_id`）。
- 校验 `1 <= slide_index <= presentation.slide_count`，落库后通过 `classroom_bus.emit("slide_change", {slide_index, changed_by})` 广播。

### 1.2 SSE 通道

- `GET /api/classroom-sessions/{session_id}/events`，支持 `Last-Event-ID` 从 `classroom_events` 表补拉，15s 心跳。
- 事件持久化在 `classroom_events`，进程内扇出（`queue.Queue`），单进程有效。
- 现有事件类型：`slide_change`、`participant_joined`、`participant_left`、`session_ended`、`agent_combo_changed`。
- 前端 `store/classroomSession.ts` 订阅上述类型；收到 `slide_change` 后无条件更新 `currentSlideIndex`。

### 1.3 学生端阅读器

- 学生加入课堂后与教师看到同一份课件（`api.getPresentation` + 缩略图 + 当前页图片）。
- 学生没有翻页控件：`goPrev/goNext/jumpTo` 与键盘左右键均被 `isTeacher` 拦截；顶栏固定显示“跟随教师翻页”。
- 刷新/重新进入时 `getSessionDetail` 返回 `current_slide_index`，因此自动定位到教师当前页。

### 1.4 Agent 课件上下文

- `build_classroom_context(db, session_id, question)`：
  - 读取 `session.current_slide_index`；
  - 查 `slides` 表当前页的 `title` 与截断到 1200 字的 `text_content`；
  - 用 `search_slides` 检索 5 个相关页（排除当前页）；
  - 生成 `ClassroomContext`（session/course/presentation/current_slide_index/current_slide/retrieval/available_pages/snapshot_at）。
- `render_context_block` 渲染“当前页 + 相关页 + [pK] 引用规则”。
- `task_service.run_task` 在课堂会话（`conversation.classroom_session_id`）中，每次提问**快照一次**上下文，写入 `task_executions.classroom_context`，并同时传给：
  - 单 Agent：`executor.run(..., classroom_context_block=ctx_block)`；
  - 多 Agent：`DiscussionRunner(classroom_context_block=..., classroom_available_pages=...)`，所有 Agent 共用同一份 block。
- 引用门控：`verify_citation` 只允许引用快照集合内的页码。
- 课堂对话：一个课堂 1:1 绑定一个 `conversation`，教师创建时确定 Agent 组合；学生加入后与教师在同一对话中提问。

### 1.5 结论

- Agent **已经**能拿到“共享页码 + 当前页标题/正文 + 相关页摘要”，并在同一轮多 Agent 讨论中复用同一快照。
- 但该上下文**永远是课堂共享页**，没有任何“学生个人阅读页”的概念。

---

## 2. 未实现 / 缺口

| # | 缺口 | 影响 |
|---|---|---|
| 1 | 没有 `navigation_mode` 字段 | 无法区分实时同步 / 自由翻页 |
| 2 | `ClassroomParticipant` 没有个人阅读页码 | 学生无法独立阅读，也无法“恢复上次位置” |
| 3 | `change_slide` 硬编码“仅教师” | 学生翻页必然 403，自由翻页模式无法实现 |
| 4 | 学生端无翻页控件 | 即使后端放开，前端也不可操作 |
| 5 | `build_classroom_context` 只读 `session.current_slide_index` | 自由翻页模式下 Agent 仍使用教师页码，学生上下文互相污染 |
| 6 | `TaskExecution` 不记录提问者 | 后端无法得知“这次提问是谁”，无法选择个人页 |
| 7 | `Message` 只有 `sender_type`，没有提问用户 id | 同上 |
| 8 | `render_context_block` 无“模式/来源/快照版本”说明 | Agent 无法区分“课堂共享页”与“学生个人页”，也没有“不得假设页面内容”的约束 |
| 9 | 上下文只取 `title + text_content` | 未利用 `blocks`（结构化元素）与 `notes`，也未声明解析缺失 |
| 10 | 前端无 PPT 翻页模式设置 | 创建课堂无法选择模式 |
| 11 | 前端无上下文标识 | 用户无法判断 Agent 实际参考了哪一页；也不能凭前端页码假装已注入 |
| 12 | 无“页面上下文版本” | 无法追踪一轮讨论使用的页码/快照 |

---

## 3. 需要修改的文件

### 后端

| 文件 | 修改 |
|---|---|
| `app/models/classroom.py` | `ClassroomSession.navigation_mode`；`ClassroomParticipant.current_slide_index` |
| `app/models/task.py` | `TaskExecution.context_user_id` |
| `alembic/versions/<new>.py` | 上述三列的迁移（down_revision = `b3c4d5e6f7a8`） |
| `app/schemas/classroom.py` | 创建入参 `navigation_mode`；SessionOut 增加 `navigation_mode`、`my_slide_index`；新增 `NavigationModeIn`、`ReadingPageIn` |
| `app/api/routes/classroom.py` | 新增 `POST /reading-page`、`PATCH /navigation-mode`；SessionOut 传入当前用户 |
| `app/services/classroom_service.py` | 创建时写模式；`build_session_out(..., user)`；新增 `change_reading_page`、`change_navigation_mode` |
| `app/services/classroom_context.py` | 按“模式 + 提问者”解析页面；快照增加 scope/version/元素/解析说明；Prompt 规则增强 |
| `app/services/task_service.py` | 用 `task.context_user_id` 解析上下文；`task_started` 事件附带上下文快照信息 |
| `app/api/routes/conversations.py`（或消息创建处） | 创建任务时写入 `context_user_id = 当前登录用户` |
| `app/schemas/conversation.py` / 事件 payload | 任务事件增加 `classroom_context` 摘要（可选字段） |

### 前端

| 文件 | 修改 |
|---|---|
| `src/types/classroom.ts` | `navigation_mode`、`my_slide_index`、事件 payload |
| `src/services/api.ts` | `changeReadingPage`、`changeNavigationMode` |
| `src/store/classroomSession.ts` | 个人页状态、独立翻页、模式切换、事件处理 |
| `src/components/classroom/CreateClassroomDialog.tsx` | “PPT 翻页方式”单选卡片（默认实时同步） |
| `src/pages/ClassroomSessionPage.tsx` | 模式标识、学生翻页控件（仅自由翻页）、同步状态、切换后跳转 |
| `src/components/classroom/MessageList.tsx` 或聊天头部 | “本轮参考：第 N 页 / 未关联课件”标识（仅来自后端事件） |

---

## 4. 需要新增的字段

```text
classroom_sessions.navigation_mode   varchar(16) not null default 'synchronized'
                                     取值：synchronized | independent
classroom_participants.current_slide_index  integer null  -- 学生个人阅读页
task_executions.context_user_id      varchar(36) null  -- 该次提问的用户（决定上下文来源）
```

`ClassroomContext` 快照新增（JSON，无需建表）：

```text
navigation_mode, context_scope(classroom|student), viewer_user_id,
presentation_title, presentation_version, total_slides,
slide_title, slide_text, slide_elements(文本块摘要), parse_limited(bool),
page_context_version(presentation_id + version + slide_index 的短哈希),
snapshot_at
```

---

## 5. 需要新增 / 调整的接口

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/api/classroom-sessions/{id}/reading-page` | 课堂参与者本人 | 仅 `independent` 模式；只更新自己的 `current_slide_index`；`synchronized` 返回 409 |
| PATCH | `/api/classroom-sessions/{id}/navigation-mode` | 课堂教师 | 切换模式；切回同步时广播当前共享页，学生统一跳转 |
| POST | `/api/classroom-sessions/{id}/slide` | 课堂教师 | 保持不变（共享页码） |
| GET | `/api/classroom-sessions/{id}` | 课堂成员 | 响应增加 `navigation_mode`、`my_slide_index` |
| POST | `/api/courses/{course_id}/classroom-sessions` | 课程教师 | 请求体增加可选 `navigation_mode`，默认 `synchronized` |

所有新增字段均为向后兼容；旧客户端不传 `navigation_mode` 时行为与现在一致。

---

## 6. 事件流设计（复用现有 classroom_bus）

```text
教师翻页（两种模式都有）
  POST /slide
    → 校验教师控制权 → session.current_slide_index 更新
    → emit slide_change {slide_index, changed_by, navigation_mode}
    → SSE 广播
    → 同步模式：所有客户端切换；自由模式：仅教师端切换（学生端忽略）

学生个人翻页（仅 independent）
  POST /reading-page
    → 校验参与者 + 模式
    → participant.current_slide_index 更新
    → emit reading_page_changed {user_id, slide_index}
    → SSE 广播；前端仅当 user_id == 自己时应用（同账号多标签页同步）

切换模式（教师）
  PATCH /navigation-mode
    → 校验教师
    → session.navigation_mode 更新
    → independent → synchronized：emit navigation_mode_changed {mode, current_slide_index}
    → synchronized → independent：保留学生个人页（若无则初始化为当前共享页）

Agent 执行
  task_started 事件增加
    classroom_context: {current_slide_index, context_scope, navigation_mode, page_context_version}
```

不新建消息系统，全部复用 `classroom_bus` / `classroom_events` / 现有 SSE。

---

## 7. Agent 上下文传递流程（目标）

```text
用户提问
  → 后端创建 task，记录 context_user_id（当前登录用户）
  → run_task 取 conversation.classroom_session_id
  → build_classroom_context(session_id, question, viewer_user_id=context_user_id)
       synchronized → page = session.current_slide_index, scope=classroom
       independent  → page = participant.current_slide_index（缺省回落教师页并标注）
  → 读取 slides[page]：title / text_content / blocks 文本 / notes
  → 生成快照（含 page_context_version）
  → 同一 task 内单 Agent 与多 Agent 全部使用该快照
  → render_context_block 注入系统/用户提示，并作为 [pK] 引用白名单
```

自由翻页模式下的默认规则（明确且固定）：

1. 学生有个人页 → 用个人页；
2. 无个人页 → 用教师当前共享页，并在页面上标注“尚未设置个人阅读页，本轮参考教师当前页”；
3. 教师提问/教师课堂公共讨论 → 始终用课堂共享页；
4. 同一轮多 Agent 讨论使用同一快照，不随执行中途翻页改变。

---

## 8. 风险与测试方案

### 风险

1. 课堂对话是**共享会话**：自由翻页模式下，消息历史仍全班可见，但每轮 Prompt 的课件上下文按提问者隔离；这是既定产品结构，本轮不拆分会话，需在报告中说明。
2. 模式切换属于运行中状态变更：切回同步会让所有学生跳转，必须二次确认并由后端确认后更新前端。
3. SSE 仅单进程有效（既有约束），多 worker 不做本轮范围。
4. 旧数据：新增列均有默认值 / 可空，迁移安全；旧课堂默认 `synchronized`，行为不变。
5. 学生端的“当前参考页”标识必须以 `task_started` 事件中的后端快照为准，禁止用前端阅读器页码推断。

### 测试方案

- 单元：`build_classroom_context` 在两种模式下选择的页码、scope、快照字段；缺省回落规则。
- API：学生改共享页 403；学生改个人页在同步模式 409、自由模式 200；学生 A 不能改学生 B 的页码；非课堂成员 403；教师切换模式、学生切换 403。
- SSE：`slide_change` / `reading_page_changed` / `navigation_mode_changed` 的 payload 与前端应用逻辑。
- 端到端：
  - 场景 A：实时同步（教师翻页 → 两学生跟随 → Agent 上下文为共享页）。
  - 场景 B：自由翻页（两学生各读不同页 → 各自 Agent 使用各自页 → 教师翻页不覆盖）。
  - 场景 C：多 Agent 同轮快照一致。
  - 场景 D：SSE 重连、刷新、重新加入、模式切换、课件替换。
- 所有测试记录真实执行结果；未执行项标记“未验证”。

---

## 9. 实施顺序

1. 本文档汇报（当前步骤）。
2. 品牌图标替换（独立，可先行）。
3. 数据库迁移 + 翻页模式（后端接口 → 前端创建/课堂界面）。
4. Agent 上下文接入（context_user_id → 上下文解析 → 快照字段 → Prompt 规则 → 上下文标识）。
5. 回归与端到端验收，输出 `PPT_SYNC_ACCEPTANCE_REPORT.md`。
