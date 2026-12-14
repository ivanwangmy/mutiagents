# CLASSROOM_OPTIMIZATION_PROPOSAL.md

> 审计阶段：第一阶段（只读审计后形成的建议，未实施）。
> 优先级定义：P0=数据安全/权限漏洞/核心业务故障；P1=生命周期与核心交互缺失；P2=体验与效率；P3=暂缓。
> 每条问题含：现状 → 问题 → 影响 → 方案 → 前端 → 后端 → 数据模型 → 风险 → 验收标准。

---

## 0. 总体判断

当前课堂的**控制面**（创建、教师翻页、模式切换、Agent 组合、结束）权限校验基本到位，且 Agent 讨论为真实运行、无前端伪造状态。最严重的问题集中在**发言入口缺乏课堂状态校验（P0）**、**退出后重入 500（P1）**、**结束后仍可改动（P1）**，以及**归档/删除完全缺失（P1）**。

建议不新增第四个 Agent、不推翻现有架构，围绕现有 `status`/`left_at`/`ClassroomEvent` 三个已有结构补齐生命周期，而不是引入复杂状态机。

---

## 1. P0（必须优先修复）

### P0-1 课堂对话可被匿名/任意用户发言，结束后仍可发言

1. **现状**：`POST /api/conversations/{id}/messages` 用 `get_optional_session`（`conversations.py:395`），对 `purpose!="design"` 无归属校验（`:132-142`）；不查课堂状态。
2. **问题**：知道 `conversation_id` 即可发言（含匿名）；教师"结束课堂"只对前端 `readOnly` 生效。
3. **影响**：权限漏洞 + 生命周期形同虚设，已结束课堂可被继续写入消息。
4. **方案**：
   - 发言前若 `conversation.classroom_session_id` 非空：强制登录 + 校验 `ClassroomParticipant`（活跃、`left_at is NULL`）+ 校验 `session.status=="active"`；教师额外校验 teacher 身份。
   - 与 `purpose=="design"` 的创建者校验合并为统一的"对话写权限"守卫。
   - `end_session` 时拒绝/停止该会话的 pending/running 任务。
5. **前端**：`QuestionInput.tsx:50-63`（`readOnly` 仅作 UX；保留），`DiscussionPanel.tsx`。
6. **后端**：`api/routes/conversations.py:390-425`、`services/conversation_service.py`、`services/classroom_service.py`（新增 `assert_can_post`）、`services/task_service.py`（结束停任务）。
7. **数据模型**：无需新增字段；复用 `Conversation.classroom_session_id`、`ClassroomParticipant.left_at`、`ClassroomSession.status`。
8. **风险**：可能影响自由讨论（必须仅对课堂会话加严，保持自由讨论匿名可用）。
9. **验收**：匿名 POST 课堂对话返回 401；非参与者返回 403；ended 课堂返回 409；已结束课堂的运行任务被停止；自由讨论匿名发言仍正常。

### P0-2 Agent 记忆/经验/任务接口零鉴权

1. **现状**：`agents.py:49-71`、`tools.py:42-184`、`experiences.py:37-104`、`memories.py:36-87`、`tasks.py:56-79` 无 `Depends(`。
2. **问题**：匿名可读写 Agent 记忆/经验、停止/恢复任务。
3. **影响**：数据篡改与越权控制；与账号体系审计 P0 重合。
4. **方案**：统一加 `require_login`；写操作（记忆/经验写入、任务停止）按角色收敛（管理员或系统内部调用）。
5. **前端**：无（前端本来就在登录态调用）。
6. **后端**：上述 5 个路由模块 + `deps.py`（复用 `require_login`/`require_admin`）。
7. **数据模型**：无。
8. **风险**：若有内部脚本匿名调用这些接口，需改为带 token 或内部开关。
9. **验收**：未登录访问全部返回 401；已登录用户不能改他人 Agent 记忆。

### P0-3 演示密码 `123456` 与手工建号

1. **现状**：`DEMO_ACCOUNTS.md:5` 明文弱密码；DB 中演示账号实际就是该密码；无复现脚本。
2. **问题**：违反 `passwords.py:64-74`，存在残留脏账号（`teacher@test.edu` 角色为 student）。
3. **影响**：开发/生产误用风险，账号不可复现。
4. **方案**：见 `ACCOUNT_SYSTEM_AUDIT.md §2`（`seed_demo_users.py` + 合规密码 + 开发环境硬门槛）。
5. **前端**：无（登录页不变）。
6. **后端**：`scripts/seed_demo_users.py`（新增）、`services/bootstrap.py`、`.env.example`。
7. **数据模型**：无（或给 `role` 加 CheckConstraint）。
8. **风险**：需提醒协作者更新本地登录密码。
9. **验收**：脚本可重复执行且幂等；生产环境执行直接退出；所有演示账号密码校验通过策略。

---

## 2. P1（生命周期与核心交互）

### P1-1 退出后重新加入 500

1. **现状**：`leave_session` 只置 `left_at`（`:507`），重入走新建分支（`:376-388`）撞唯一约束。
2. **方案**：重入时若找到同 `(session,user)` 记录（含已退出），**复用并重置** `left_at=NULL`、`last_seen_at=now`，emit `participant_rejoined`（可复用 `participant_joined`）；不新建行。
3. **前端**：`ClassroomSessionPage.tsx:351-363` 加二次确认；`ClassroomHubPage.tsx:141-157` 进入时走同一路径。
4. **后端**：`services/classroom_service.py:327-396`。
5. **数据模型**：无；可考虑给 `ClassroomParticipant` 加 `rejoin_count`（可选，P3）。
6. **风险**：旧事件中的 participant id 复用，需保证前端按 user_id 而非 id 去重。
7. **验收**：退出→重入 200；`classroom_participants` 无重复行；SSE 收到 join 事件。

### P1-2 结束无幂等、结束后仍可改动、不停任务

1. **现状**：见 `CLASSROOM_LIFECYCLE_AUDIT.md` L2/L3/L5。
2. **方案**：
   - 所有变更操作（翻页/模式/Agent/加入/发言）统一前置 `assert_session_active`。
   - `end_session` 幂等：已 ended 直接返回当前状态，不覆盖 `ended_at`、不重复 emit。
   - `end_session` 调 `task_service.stop_task` 停止该会话运行中的任务。
3. **前端**：`ClassroomSessionPage.tsx:365-378`（已有确认）；`ended` 只读态保留。
4. **后端**：`classroom_service.py:305-542`、`task_service.py`。
5. **数据模型**：无。
6. **风险**：任务停止需考虑正在写消息的一致性（用终态事件收尾）。
7. **验收**：重复 end 幂等；ended 课堂翻页/加入返回 409；运行任务在 end 后终止。

### P1-3 归档与删除

1. **现状**：完全缺失；只有 `active → ended`。
2. **方案**（建议最小实现）：
   - 新增 `status="archived"`（仅教师可对 ended 课堂操作），**不新增 `archived_at` 字段**以避免过度设计；用 `ended_at` + status 表达。
   - 归档课堂不在默认列表显示（`include_archived` 开关），但仍可回看。
   - **删除**：仅教师可删除自己创建的 ended/archived 课堂；软删除（`deleted_at`）而非硬删，保留 `messages`/`learning_events`/PPT。
   - 归档/删除均需二次确认。
3. **前端**：`ClassroomHubPage.tsx`（归档筛选 Tab）、`api.ts`（`archiveSession`/`deleteSession`）、`ClassroomSessionPage.tsx`（操作入口 + 确认）。
4. **后端**：`classroom_service.py`、`api/routes/classroom.py`、`schemas/classroom.py`。
5. **数据模型**：新增 `ClassroomSession.deleted_at`（可空）；`status` 支持 `archived`。
6. **风险**：软删后的回看权限、SSE/事件历史是否可见需明确；避免级联删除学情证据。
7. **验收**：学生不能归档/删除；归档课堂不进默认列表但可回看；删除后消息与学情证据仍可从数据库查到；二次确认存在。

### P1-4 课件删除保护失效

1. **现状**：`presentation_service.py:242` 检查 `status=="live"`，真实课堂是 `"active"`（`:260`）。
2. **方案**：统一状态常量，把检查改为 `status=="active"`；正在使用中的课件禁止软删（返回 409）。
3. **前端**：`CreateClassroomDialog.tsx:415-467`（课件选择）：对已软删课件不可见。
4. **后端**：`services/presentation_service.py:237-253`。
5. **数据模型**：无。
6. **风险**：历史课堂引用的课件若曾误删，需检查存量数据并修复。
7. **验收**：active 课堂使用的课件删除返回 409；ended 课堂课件可删除且历史课堂仍可展示（或明确提示不可读）。

### P1-5 SSE 结束后的事件回放

1. **现状**：end 把所有参与者置 `left_at`（`:533-534`），SSE 要求活跃参与者（`classroom.py:211`），结束后无法订阅，`classroom_events` 70 条无法回放。
2. **方案**：SSE 订阅条件放宽为"活跃参与者 **或** 有回看权限的课程成员/教师"，且仅允许回放只读事件；实时事件在 ended 后不再 emit。
3. **前端**：`store/classroomSession.ts:104-189`（ended 时仍可连 SSE 回放）；`ClassroomSessionPage.tsx:183-185` 去掉非 active 自动断连。
4. **后端**：`api/routes/classroom.py:198-263`、`events/classroom_bus.py:73-82`。
5. **数据模型**：无。
6. **风险**：结束后继续长连接资源占用；设置回放超时。
7. **验收**：ended 课堂可用 `Last-Event-ID` 回放历史事件；无新实时事件写入。

---

## 3. P2（体验与效率）

| 编号 | 问题 | 方案 | 前端 | 后端 | 验收 |
|---|---|---|---|---|---|
| P2-1 | 学生"离开课堂"无确认 | 复用结束确认样式加 `window.confirm` | `ClassroomSessionPage.tsx:351-363` | 无 | 离开有确认 |
| P2-2 | 历史消息硬上限 200、无分页 | 提供 `before` 游标分页 | `MessageList.tsx`、`DiscussionPanel.tsx` | `conversation_service.py:126-135` | >200 条可向前加载 |
| P2-3 | SSE 重连不带更新后的 `lastEventId`（`classroomSession.ts:117,133-134`）；任务流固定 `0`（`classroom.ts:542`） | 重连时重建 URL 携带最新 id，或改用 header `Last-Event-ID`；显式补拉 `events_since` | 两个 store | `api.ts` | 断线重连后无事件丢失 |
| P2-4 | 切回同步模式未重置学生个人页（L6） | 后端切模式时把学生 `current_slide_index=NULL`，前端同步模式忽略个人页 | `classroomSession.ts:143-168` | `classroom_service.py:469-491` | 再切自由模式回到共享页 |
| P2-5 | 课堂中心无搜索/筛选 | 增加按课程/状态/时间筛选 | `ClassroomHubPage.tsx` | 可选后端参数 | 可按条件过滤 |
| P2-6 | `platform_admin` 名实不符 | 改名或放开权限（见账号审计 §2.3） | 无 | `admin.py`、`courses.py:315-316` | 角色语义一致 |
| P2-7 | 死代码文案"正在自动重连并补拉遗漏事件…" | 删除未被引用的 `ClassroomLayout.tsx:62-66`，或实现补拉 | `ClassroomLayout.tsx` | 随 P2-3 | 文案与实际一致 |

---

## 4. P3（暂缓）

- 课堂 `scheduled` 待开始阶段与预约流程（当前业务不需要）。
- 学生个人记录清理（与公共历史分离的复杂权限设计，待真实需求）。
- 多 worker SSE 共享总线（先保持单进程，必要时接 Redis）。
- 独立回放/时间线页面（现有只读会话页已覆盖基本需求）。
- `archived_at` 独立字段（用 status 即可表达）。

---

## 5. 明确不做（约束）

- 不新增第四个 Agent。
- 不破坏自由讨论的匿名可用性（P0-1 的加严只针对课堂会话）。
- 不删除 Agent 记忆/知识检索/工具调用能力。
- 不破坏 PPT 实时同步与自由翻页。
- 不删除学情证据与历史消息（删除课堂采用软删）。
- 不用 Mock/定时器伪造 Agent 状态（现有实现已是真实事件驱动，保持）。
