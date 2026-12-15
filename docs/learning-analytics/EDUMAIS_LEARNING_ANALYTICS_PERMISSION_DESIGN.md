# EduMAIS 学情分析系统——权限与隐私设计

> 第一轮交付物 4/5。设计日期：2026-12-15。本轮只设计，不改代码/数据库。
> 前置：`CURRENT_STATE_AUDIT.md`、`TARGET_ARCHITECTURE.md`、`DATABASE_DESIGN.md`。

---

## 0. 最高优先级结论

**现状存在一处必须优先修复的隐私缺口**：`conversations.purpose="chat"` 的自由讨论在后端**没有归属校验**——`list_conversations`、`get_conversation`、`list_messages`、`send_message` 只挡 `purpose="design"`，任何持 conversation_id 的用户（含教师、其他学生、匿名者）都能读取和发言。这直接违反任务书"学生私人自由讨论不能默认开放给任课教师"。本设计的权限方案以此为第一优先。

---

## 1. 权限总原则

1. **后端强制**：所有数据过滤在后端基于认证身份完成；前端不传 `student_id` 作为查询参数取他人数据。
2. **身份来自会话**：`student_id` 由 `request.state.session.user` 解析（`app/api/deps.py`），不信任请求体/查询参数。
3. **课程归属校验**：任何课程数据读取前校验 `course_members` 有效成员（`left_at IS NULL`）或教师为课程负责人。
4. **默认最小披露**：教师端默认群体统计 + 匿名典型问题，不含学生私人讨论。
5. **Mia 不绕过**：Mia 只能通过 `learning_analytics_query`/`learning_evidence_query` 工具取数，工具 handler 内做与 API 相同的权限校验 + 访问审计。
6. **审计留痕**：每次学情读取写 `learning_access_logs`（已有机制）。

---

## 2. 角色权限矩阵

| 数据/操作 | 学生（本人） | 学生（他人） | 教师（负责课程） | 教师（非负责课程） | 管理员 | Mia |
|---|---|---|---|---|---|---|
| 本人单课程学情 | ✅ | ❌ | — | — | — | ✅（工具，本人身份） |
| 本人跨课程学情 | ✅（仅有权课程） | ❌ | — | — | — | ✅ |
| 课程整体学情 | ❌ | ❌ | ✅ | ❌ | 仅审计 | ✅（工具，课程身份） |
| 课程内某学生证据 | 仅本人 | ❌ | ✅（课程+在课，含匿名） | ❌ | ❌ | ✅（工具） |
| 私人自由讨论内容 | 仅自己创建/参与 | ❌ | ❌（默认） | ❌ | ❌ | ❌ |
| 设计讨论（purpose=design） | 仅创建者 | ❌ | 仅创建者 | ❌ | ❌ | ❌ |
| 访问日志 | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |
| 保留期清理 | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |

---

## 3. 学生端权限规则

### 3.1 单课程个人学情

- 入口：`GET /learning/me/overview`（已有）。
- 后端：从会话解析 `student_id`；校验 `course_members(course_id, user_id=student_id, left_at IS NULL)`；否则 403。
- 前端：不传 student_id；课程从路由 `:courseId` 来，仍由后端校验成员资格。
- 跨课程：`build_student_overview` 只汇总该学生有权访问的课程（`learning_service` 已有按成员过滤逻辑，需复核）。

### 3.2 讨论数据进入个人学情

- 课程关联讨论（`course_id` 非空 + 用户有权限）→ 可进入本人学情证据。
- 私人自由讨论（`course_id` 为空）→ **可**进入本人学情（学生看自己），但 `source_type='private_discussion'` 标记，**不进入教师端课程聚合**。
- 非学习性闲聊 → 不提取为证据（第三轮提取规则）。

### 3.3 禁止越权

- 学生改 URL/请求体中的 student_id/course_id → 后端一律以会话身份为准，参数中的他人 ID 被忽略或拒绝。
- 学生退课（`left_at` 非空）→ 失去该课程学情访问权。

---

## 4. 教师端权限规则

### 4.1 课程整体学情

- 入口：`GET /courses/{id}/learning/overview`（已有）、`analytics_snapshots(scope=course)`。
- 后端：`_require_owned_course(db, course_id, user)`——教师须为 `courses.teacher_id` 或 `course_members.member_role='teacher'`（沿用 `learning.py:36-69`）。
- 禁止通过改 `course_id` 访问他人课程（任务书第五轮重点验收项）。

### 4.2 聚合口径与匿名化

- `coverage_rate = 有足够证据学生数 / 课程相关学生数`（**不含未参与学生**，也不把未参与判为困难）。
- `student_concept_states` 聚合时，仅纳入 `conversation_visibility IN ('course','classroom')` 的证据；`private_discussion` 一律排除。
- 典型学生回答展示前匿名化（去姓名/学号），且仅当样本量 ≥ 阈值（建议 ≥ 5 人）才展示群体结论；低于阈值标记"样本不足，不展示"。
- 不擅自开放"个体学生报告"——第五轮明确说未来独立设计授权，不在本系统擅自开。

### 4.3 教师访问审计

`learning_access_logs` 记录教师对课程学情与证据的访问（`actor_id/actor_role/course_id/scope/purpose/result_count/occurred_at`），管理员可查。

---

## 5. 自由讨论可见性改造（核心修复）

### 5.1 数据模型

`conversations` 新增 `visibility: String(16)`，取值：
- `classroom`：课堂对话（`classroom_session_id` 非空）；
- `course`：课程公共讨论（`course_id` 非空，`purpose='chat'`）；
- `private`：学生私人讨论、教师设计讨论（`purpose='design'` 或 `course_id` 为空）。

### 5.2 历史回填规则（需人工确认，禁止猜测）

- `purpose='design'` → `private`；
- `classroom_session_id` 非空 → `classroom`；
- `course_id` 非空且 `created_by` 为学生 → 默认 `private`（保守，宁可少开放）；
- `course_id` 非空且 `created_by` 为教师 → `course`；
- 其余 → `private`。

> 第二轮执行前须人工确认上述回填规则；对无法确定归属的记录标 `pending`，不默认开放给教师。

### 5.3 读取端点强制过滤

| 端点 | 现状 | 改造后 |
|---|---|---|
| `list_conversations` | 默认返回全部（仅挡 design） | 只返回 `created_by=本人` 或 `visibility IN ('course','classroom')` 且本人有课程权限的会话 |
| `get_conversation` | 仅挡 design | 非本人私有会话须 `visibility` 允许 + 课程成员校验 |
| `list_messages` / `send_message` | 仅挡 design | 同上；私有会话仅创建者/参与者可读写 |
| 教师学情聚合 | 未区分来源 | 只纳入 `visibility IN ('course','classroom')` 证据 |

---

## 6. Mia 权限约束

-  Mia 的工具调用经 `resolve_current_user(session, conversation_id)`（`learning_analytics.py:80-88`）；无登录用户 → `_denied`。
- 学生身份：工具只返回该学生本人数据；教师身份：须指定本人负责课程的学生，否则拒绝（`learning_evidence_query.access_allowed`）。
- Prompt 注入：Mia prompt 已有"不引用其他学生数据""越权明确拒绝"边界（`mia.md` 第五节）；后端工具层独立校验，不依赖 prompt 自觉。
- 数据不泄露：Mia 回答中不拼接无权限的学习记录；`analytics_snapshots` 钻取链接也须带权限校验。

---

## 7. 管理员权限

- 仅可访问 `learning_access_logs` 与执行保留期清理（已有 `/admin/learning/*` 路由 + `require_admin`）。
- 不默认查看学生个体学情内容（与任务书一致）。

---

## 8. 权限验收清单（对应各轮测试要求）

1. 学生 A 不能查看学生 B 的学情/证据。
2. 学生 A 改 student_id 参数无效。
3. 学生 A 只能看有权课程；退课后失效。
4. 教师 A 不能看教师 B 的课程学情（改 course_id 无效）。
5. 教师聚合不含私人讨论（visibility 过滤生效）。
6. 小样本群体不暴露可识别个体信息。
7. Mia 工具越权调用被拒（学生查他人、教师查他课）。
8. Prompt 注入不能使 Mia 泄露无权限记录。
9. 每次学情读取均有 `learning_access_logs` 记录。
10. 课程软删后证据仍可按权限追溯，但不误开放。

---

## 9. 待确认事项（提交人工）

1. 历史讨论 `visibility` 回填规则（§5.2）是否接受保守默认 `private`。
2. 教师端群体结论的最小样本阈值（建议 5）。
3. 是否允许教师查看匿名化个体典型回答（建议：允许，但仅课程来源且匿名）。
4. 管理员是否需要在特定合规场景下查看个体学情（建议：默认不开）。
