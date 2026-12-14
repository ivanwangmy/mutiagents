# CLASSROOM_LIFECYCLE_AUDIT.md

> 审计阶段：第一阶段（只读审计）。本文件仅记录事实与风险，未修改代码、数据库或文件。
> 范围：智播课堂后端模型 / 服务 / 路由 / SSE / PPT / 对话与任务关联，以及本地开发库只读查询。
> 日期：2026-12-13

---

## 1. 系统定位（现状核对）

- 三个 Agent 固定为 `alex / mia / ethan`（`backend/app/agents/config.py:13`），无第四个。
- 智播课堂由教师创建与管理，学生通过邀请码加入；自由讨论由用户自主发起。二者共享 Agent 能力，但课堂有独立的参与者、翻页与事件机制。
- 课堂会话与对话是 **1:1 绑定**（`models/conversation.py:40-45`、`classroom_service.py:124-154`），创建课堂时即建立对话（`:278-279`）。

---

## 2. 课堂完整生命周期现状

### A. 创建（→ active）

- 路由 `POST /api/courses/{course_id}/classroom-sessions`（`api/routes/classroom.py:35-54`）。
- 服务 `create_session` `services/classroom_service.py:204-281`：
  - 校验课程存在、创建者是课程教师（`:213-217`）、课件属于课程且 `slide_count>=1`（`:219-231`）。
  - 校验 Agent 组合（`:233-238`），生成 12 位邀请码（`:240-251`）。
  - **创建即 `status="active"`、`started_at=now`、`current_slide_index=1`**（`:253-264`）。
  - 教师自动成为 teacher 参与者（`:267-275`），并建立 1:1 对话（`:278-279`）。
- **没有 scheduled 阶段、没有课堂简介字段**（前端也明确不收集：`CreateClassroomDialog.tsx:343-345`）。

### B. 进行中

- 加入 `join_session` `:327-396`：邀请码路径**任何登录用户可用**（`:338-347`），session_id 路径要求课程在册（`:349-352`）；重复加入仅刷新心跳，退出过则新建（见 D）。
- 教师翻页 `change_slide` `:408-429`；学生自由模式个人页 `change_reading_page` `:432-466`；模式切换 `change_navigation_mode` `:469-491`；Agent 组合 `update_session_agents` `:305-324`。
- 发言走 `POST /api/conversations/{id}/messages`（`api/routes/conversations.py:390-425`）→ `task_service` 启动真实 Agent 讨论。
- SSE：`GET /api/classroom-sessions/{id}/events`（`classroom.py:198-263`），事件持久化在 `classroom_events` 表（`models/classroom.py:103-119`），支持 `events_since` 回放（`events/classroom_bus.py:73-82`）。

### C. 退出

- `leave_session` `classroom_service.py:494-515`：仅把当前参与者 `left_at=now` 并 emit `participant_left`，**不改 session.status**。
- 路由 `classroom.py:172-182`；前端 `api.ts:752-755`、`ClassroomSessionPage.tsx:351-363`（无二次确认）。

### D. 结束

- `end_session` `classroom_service.py:518-542`：教师校验（`_is_teacher_controller`）→ `status="ended"` + `ended_at` → 所有参与者置 `left_at` → emit `session_ended`。
- 路由 `classroom.py:185-195`；前端有确认 `ClassroomSessionPage.tsx:365-378`，结束后前端只读（`419-420,849-861,932-933`）。
- **后端无幂等校验、无状态前置校验、不停任务、不禁言**（见 §5）。

### E. 历史

- 列表 `list_sessions` `:284-302`：`include_ended=false` 只返回 active。
- 详情回看 `get_session_detail` `:157-170`：活跃参与者可看；`status!="active"` 且（课程教师或在册成员）可看，否则 403。
- 前端课堂中心 active/history 两个 Tab（`ClassroomHubPage.tsx:28,109-123,239-256`），"查看回放"仍跳同一会话页（`:349-362`）。
- 消息历史 `GET /api/conversations/{id}` → `conversation_service.list_messages`（`:126-135`），**硬上限 200 条、无分页**。

### F. 归档 / 删除

- **课堂无任何删除/归档端点**：`classroom.py` 无 DELETE，`classroom_service.py` 无 `delete_session`/`archive_session`，模型无 `archived_at`/`deleted_at`。
- 数据库实测 `classroom_sessions` 15 列，确认无归档/删除字段。
- 只有课件 Presentation 有软删除（`presentation_service.py:237-253`），但其"使用中"保护检查 `status=="live"`，而真实课堂是 `"active"`——**保护失效**。
- 学生个人记录清理：无任何端点。

---

## 3. 状态机与数据模型

### 3.1 状态事实

| 值 | 来源 | 说明 |
|---|---|---|
| `scheduled` | 模型默认 `classroom.py:51` | **全代码库无写入**，死默认值 |
| `active` | 创建时 `:260` | 实际初始态 |
| `ended` | 结束时 `:523` | 实际终态 |
| `live` | `presentation_service.py:242` | **幽灵值**，生产代码从不写，保护逻辑失效 |
| `archived` | 仅 courses/curriculum | 课堂从未使用 |

无枚举约束（`String(16)`），无 `archived_at`/`deleted_at` 字段。

### 3.2 关键模型

- `ClassroomSession`（`models/classroom.py:27-70`）：字段含 `invite_code`、`status`、`navigation_mode`、`current_slide_index`、`started_at`、`ended_at`、`conversation_id`。
- `ClassroomParticipant`（`:73-100`）：`(session,user)` 唯一约束（`:76-78`），`role`、`current_slide_index`（个人页）、`joined_at`、`left_at`、`last_seen_at`。
- `ClassroomEvent`（`:103-119`）：自增 id、event_type、payload、created_at，用于 SSE 回放。
- `LearningEvent.classroom_session_id` 为 `SET NULL`（`models/learning.py:52-54`）；`Conversation.classroom_session_id` 为 `SET NULL`（`models/conversation.py:40-45`）——删除课堂时数据倾向保留。

### 3.3 数据库只读快照

- `classroom_sessions`：**active=5 / ended=7，共 12**；无 scheduled/live/archived。
- `classroom_participants` 共 15，活跃（`left_at is NULL`）5；`classroom_events` 70 条。
- 12/12 课堂的 1:1 对话绑定完整。
- `navigation_mode` 12 条全为 `synchronized`（自由翻页无真实数据）。

---

## 4. 教师端 / 学生端权限矩阵

判定函数集中在 `classroom_service.py:173-201`（`_is_participant`、`_is_teacher_controller`）与 `:38-50`（`_is_active_course_member`）。

| 操作 | 后端判定 | 学生 |
|---|---|---|
| 创建课堂 | `course.teacher_id == user.id`（`:216-217`） | 否 |
| 详情/回看 | 活跃参与者；结束后教师/课程成员（`:157-170`） | 进行中可，结束后限课程成员 |
| 列表 | 教师或课程成员（`:293-296`） | 仅自己课程 |
| 邀请码加入 | 仅登录（`:338-347`） | 可 |
| session_id 加入 | 课程在册（`:349-352`） | 在册可 |
| 教师翻页 / 切模式 / 改 Agent | `_is_teacher_controller`（`:411,473,312`） | 否 |
| 学生改阅读页 | independent + 本人 student（`:436-452`） | 仅自由模式本人 |
| 退出 | 无前置（`:497-514`） | 可 |
| 结束 | `_is_teacher_controller`（`:521-522`） | 否 |
| SSE 订阅 | `_is_participant`（`classroom.py:211-212`） | 仅活跃参与者 |
| **发言** | **无课堂/参与者/状态校验**（`conversations.py:390-425`） | **可，甚至匿名** |

> 课堂路由全部 `get_current_session`（强制登录）；唯一例外是发言路由用 `get_optional_session`（`conversations.py:395`）。

---

## 5. 主要缺口与风险

| 编号 | 缺口 | 证据 | 影响 |
|---|---|---|---|
| L1 | 退出后重新加入 → **唯一约束冲突 500**：退出不删参与者行（`:507`），重入走新建分支（`:376-388`）撞 `(session,user)` 唯一约束（`classroom.py:76-78`） | `classroom_service.py:494-515,376-388` | 学生退出后无法回到课堂；无测试覆盖 |
| L2 | 结束无幂等：重复 end 覆盖 `ended_at`、重复 emit（`:521-541`） | 同上 | 事件重复、数据失真 |
| L3 | 结束后仍可翻页/切模式/改 Agent/加入：这些方法不查 `session.status`（`:327-491`） | 同上 | 历史课堂被改动 |
| L4 | **结束后可继续发言**：发言路由不查课堂状态，前端 `readOnly` 可绕过（`conversations.py:390-425`、`ClassroomSessionPage.tsx:419-420`） | 同上 | P0：禁言形同虚设 |
| L5 | 结束不停任务：`end_session` 不调 `stop_task`（对比 `tasks.py:57-63`） | `classroom_service.py:518-542` | Agent 继续执行、资源浪费 |
| L6 | 切回同步模式未重置学生个人页：注释声明归位（`:472`）但实现只 emit（`:481-490`） | 同上 | 再切自由模式跳回旧页 |
| L7 | SSE 结束后不可回放：SSE 要活跃参与者（`classroom.py:211`），end 把全部参与者置 `left_at`（`:533-534`） | 同上 | 70 条事件无法通过 SSE 回放 |
| L8 | 历史消息上限 200、无分页（`conversation_service.py:127,133`） | 同上 | 长课堂丢历史 |
| L9 | 凭邀请码加入但非课程成员者，结束后失去回看权限（`:163-166`） | 同上 | 回放权限口径不一致 |
| L10 | 无归档、无课堂删除、无学生记录清理能力 | `classroom.py`（无 DELETE）、模型无字段 | 数据只增不减 |
| L11 | 课件删除保护失效：`status=="live"` vs 实际 `"active"`（`presentation_service.py:242`、`classroom_service.py:260`） | 同上 | 在用课件可被软删，语义混乱 |
| L12 | SSE 仅单进程（`events/classroom_bus.py:1-6`），队列满丢弃（`:49-55`） | 同上 | 多 worker 丢实时事件 |
| L13 | Agent 消息走 `event_broker`（`messaging/bus.py:124-128`），不在课堂 SSE 通道 | 同上 | 两套事件流，排障复杂 |

### 与用户清单逐条对照

- **退出 vs 离开 vs 结束 vs 删除**：目前只有"退出（leave）"和"结束（end）"两种，且实现混淆（退出不改状态、结束无幂等）；教师离开页面不自动结束（符合预期），但课堂无删除/归档。
- **学生退出后恢复**：后端 500（L1），前端无确认。
- **教师刷新/断线**：前端靠 `getSessionDetail` 恢复（`store/classroomSession.ts:109-111`），SSE 重连未真正续传 lastEventId（详见前端审计 B1）。
- **多学生并发**：唯一约束保证不重复加入，但退出/重入有争用（L1）；翻页无乐观锁。
- **PPT 上传失败/解析失败**：`Presentation.render_status`/`parse_warnings` 有模型字段，课堂创建要求 `slide_count>=1`（`:219-231`），但无课件删除对历史的保护（L11）。

---

## 6. 关键文件索引

| 主题 | 路径:行号 |
|---|---|
| 课堂模型/约束 | `backend/app/models/classroom.py:27-119` |
| 课堂服务（全函数） | `backend/app/services/classroom_service.py:34-542` |
| 课堂路由 | `backend/app/api/routes/classroom.py:35-263` |
| 状态/模式迁移 | `backend/alembic/versions/{3e2348350870,f1a2b3c4d5e6,c9d0e1f2a3b4}_*.py` |
| SSE 事件总线 | `backend/app/events/classroom_bus.py:1-82` |
| 课堂上下文装配 | `backend/app/services/classroom_context.py:31-270` |
| 任务与发言 | `backend/app/services/task_service.py:48-208`、`api/routes/conversations.py:390-425` |
| 消息历史 | `backend/app/services/conversation_service.py:86-135` |
| 课件软删 | `backend/app/services/presentation_service.py:237-253` |
| 前端 API | `frontend/src/services/api.ts:705-763` |
| 前端 SSE | `frontend/src/store/classroomSession.ts:104-189` |
