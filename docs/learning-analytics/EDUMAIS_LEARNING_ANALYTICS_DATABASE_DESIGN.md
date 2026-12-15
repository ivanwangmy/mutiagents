# EduMAIS 学情分析系统——数据库设计

> 第一轮交付物 3/5。设计日期：2026-12-15。本轮只设计，不改数据库、不写迁移。
> 前置：`CURRENT_STATE_AUDIT.md`、`TARGET_ARCHITECTURE.md`。
> 现状基线：PostgreSQL + SQLAlchemy 2.x + Alembic（HEAD `a7b8c9d0e1f2`，23 个迁移），41 张 ORM 业务表。

---

## 0. 设计总原则

1. **严禁重复建表**：已有功能的表只扩展，不重建（任务书 4.1 的五选一决策逐表给出）。
2. **教师端/学生端共用**：所有新表以 `course_id + student_id` 为核心，无教师专用副本。
3. **原始证据不可覆盖**：新证据以新增行 + 状态重算更新，不 UPDATE 历史证据内容。
4. **幂等**：靠唯一约束 + 版本字段防重复提取。
5. **软删兼容**：课程/课堂软删按现有策略，不无条件级联删除证据。
6. **不引入新数据库/新框架**：沿用 PostgreSQL、JSON 列、Alembic batch（SQLite 兼容）。

---

## 1. 逐表决策总表（任务书 4.1 要求：保留/扩展/关联/新增/不创建）

### 1.1 基础关系

| 目标表 | 真实表 | 决策 | 说明 |
|---|---|---|---|
| users | `users` | **保留** | 已满足；角色建议补 DB CHECK（可选，非阻断） |
| courses | `courses` | **保留** | 已有 status/deleted_at；建议补独立 `archived_at/archived_by`（可选） |
| course_memberships | `course_members` | **保留** | `uq(course_id,user_id)` + `left_at` 已满足 |
| classrooms | `classroom_sessions` | **保留** | 已有 course_id/teacher_id/deleted_at |
| discussion_sessions | `conversations` | **扩展** | 新增 `visibility`（private/course/classroom）字段；现有 course_id/classroom_session_id/purpose 保留 |

### 1.2 原始数据

| 目标表 | 真实表 | 决策 | 说明 |
|---|---|---|---|
| discussion_messages | `messages` | **扩展**（优先加伴随表） | message 上缺归属；新增 `message_learning_context` 伴随表写入时快照归属，避免改核心写路径 |
| agent_interactions | `task_executions` + `messages` + `tool_calls` | **保留** | 已有完整交互/工具明细；完整 prompt 未落库（见 §5 决策） |
| learning_activities | `learning_events` | **扩展** | 补 `classroom_session_id` 实际写入、`slide_index`、`source_kind` |
| classroom_participations | `classroom_participants` | **保留** | 已满足 |

### 1.3 学习证据（核心）

| 目标表 | 真实表 | 决策 | 说明 |
|---|---|---|---|
| learning_evidence | `knowledge_evidence`（已有）+ 分层扩展 | **扩展现有为主，按需新增** | 现有 `knowledge_evidence` 已是知识点级证据，扩展字段即可覆盖目标，不新建同名表造成双口径 |
| evidence_concept_links | 无 | **新增** | 支持一证据关联多知识点（现有 evidence 单点粒度） |
| learning_evidence（行为/过程/结果分层） | 见 §3 | **扩展** | 通过 `evidence_layer` 字段分层，不建三张表（避免割裂查询） |

### 1.4 知识体系

| 目标表 | 真实表 | 决策 | 说明 |
|---|---|---|---|
| knowledge_concepts | `knowledge_points` | **保留并复用** | 已有稳定 UUID、name/definition/misconceptions、status；不新建 concept 表 |
| course_concepts | `knowledge_points.course_id` + `curriculum_courses` | **保留** | 知识点已关联 course_id 与 curriculum_course_id，满足"同一知识点关联多课程"预留（后续可扩展多对多映射表） |
| concept_relationships | `knowledge_links` | **保留并复用** | 已有 from/to/relation_type/prerequisite 语义与审核状态 |

### 1.5 学情结果

| 目标表 | 真实表 | 决策 | 说明 |
|---|---|---|---|
| student_concept_states | 无 | **新增** | 学生×课程×知识点状态（核心缺口） |
| student_learning_analytics | `learning_service.build_student_overview`（计算型，无表） | **新增**（快照化） | 用 `analytics_snapshots(scope=student)` 持久化，不建宽表 |
| course_learning_analytics | `build_course_overview`（计算型，无表） | **新增**（快照化） | 用 `analytics_snapshots(scope=course)` 持久化 |
| learning_trends | 无（现有趋势为实时计算） | **不新建表** | 由 `analytics_snapshots` 时序派生，避免数据冗余 |
| learning_recommendations | 无 | **新增** | 保存 Mia 建议 + 关联证据/快照 |
| analytics_snapshots | 无 | **新增** | 可追溯与持续成长的核心表 |

---

## 2. 新增表详细设计

> 字段类型遵循现有规范：主键 `String(36)` UUID；时间 `DateTime(timezone=True)`；JSON 用 `JSON` 列；必填外键按现有 ondelete 策略（用户/课程用 RESTRICT 或 CASCADE 视语义，证据表建议 SET NULL 或软删兼容）。

### 2.1 `message_learning_context`（消息归属伴随表）

解决"message 无 student_id/course_id/classroom_session_id/slide"的根因。写入消息时由后端一次性快照归属，避免后续多跳软关联。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | String(36) PK | UUID |
| `message_id` | FK→messages.id, UNIQUE, CASCADE | 一条消息一条归属 |
| `student_id` | FK→users.id, SET NULL, 可空 | 经 task_executions.context_user_id 解析；Agent 消息为 NULL |
| `course_id` | FK→courses.id, SET NULL, 可空 | 经 conversation.course_id 解析 |
| `classroom_session_id` | FK→classroom_sessions.id, SET NULL, 可空 | 经 conversation.classroom_session_id 解析 |
| `slide_index` | Integer, 可空 | 来自 classroom_context 快照 current_slide_index |
| `sender_kind` | String(16) | user / agent / system（冗余便于查询，与 sender_type 同步） |
| `conversation_visibility` | String(16) | private/course/classroom，供教师聚合过滤 |
| `created_at` | DateTime | 快照时间 |

唯一约束：`uq_message_learning_context_message(message_id)` → 幂等。

### 2.2 `evidence_concept_links`（证据—知识点多对多）

| 字段 | 说明 |
|---|---|
| `id` | String(36) PK |
| `evidence_id` | FK→knowledge_evidence.id, CASCADE |
| `knowledge_point_id` | FK→knowledge_points.id, SET NULL |
| `match_type` | exact / candidate / unmatched / pending_review |
| `confidence` | Float |
| `created_at` | DateTime |

唯一约束：`uq_evidence_concept(evidence_id, knowledge_point_id)`。

### 2.3 `student_concept_states`（学生知识状态，核心）

| 字段 | 说明 |
|---|---|
| `id` | String(36) PK |
| `student_id` | FK→users.id, RESTRICT |
| `course_id` | FK→courses.id, RESTRICT |
| `knowledge_point_id` | FK→knowledge_points.id, SET NULL |
| `mastery_level` | String(16)：not_assessed/emerging/developing/proficient/needs_support |
| `confidence` | Float（状态置信，非掌握度） |
| `evidence_count` | Integer |
| `positive_count` / `negative_count` | Integer |
| `independent_count` | Integer（独立证据数，防止复述虚高） |
| `last_evidence_at` / `last_analyzed_at` | DateTime |
| `analysis_version` | String(32) |
| `state_reason` | JSON（判定依据：证据类型分布、时间、提示情况） |

唯一约束：`uq_student_concept_state(student_id, course_id, knowledge_point_id)`。
索引：`ix_scs_course_point(course_id, knowledge_point_id)`、`ix_scs_student(student_id, course_id)`。

**状态判定规则（必须规则化，不由模型直接写 mastery_level）**：
- 无有效证据 → `not_assessed`（**绝不因未参与判为不会**）；
- 仅接触/提问 → `emerging` 或维持 `not_assessed`；
- 有提示后正确 + 过程证据 → `developing`；
- 多次独立正确 + 结果证据、时间跨度稳定 → `proficient`；
- 反复错误且经后续验证仍困难 → `needs_support`；
- 历史 strong 独立掌握 + 最近一次错误 → 维持原状态 + `needs_observation` 标记（不直接退步）。

### 2.4 `analytics_snapshots`（可追溯 + 持续成长核心）

| 字段 | 说明 |
|---|---|
| `id` | String(36) PK |
| `scope` | String(16)：student / course |
| `student_id` | FK→users.id, 可空（course scope 为 NULL） |
| `course_id` | FK→courses.id, RESTRICT |
| `conclusion_text` | Text（Mia/系统生成的结论） |
| `evidence_ids` | JSON（引用的 knowledge_evidence.id 列表） |
| `concept_ids` | JSON |
| `student_count` / `evidence_count` | Integer |
| `coverage_rate` | Float（有足够证据学生数 / 课程相关学生数） |
| `main_error_types` | JSON |
| `source_classrooms` / `source_activities` | JSON（来源课堂 ID / 活动类型） |
| `generated_at` | DateTime |
| `analysis_version` / `prompt_version` / `model_version` | String（生成过程可追溯） |
| `data_insufficient` | Boolean（为 true 时结论仅为"数据不足"提示） |

索引：`ix_snap_scope_course_time(scope, course_id, generated_at)`、`ix_snap_student(student_id, generated_at)`。

### 2.5 `learning_recommendations`

| 字段 | 说明 |
|---|---|
| `id` | String(36) PK |
| `scope` | student / course |
| `student_id` / `course_id` | 同快照语义 |
| `snapshot_id` | FK→analytics_snapshots.id |
| `content` | Text（具体可执行建议） |
| `evidence_ids` | JSON（建议依据） |
| `generated_at` / `analysis_version` | DateTime / String |

---

## 3. 扩展表字段清单

### 3.1 `knowledge_evidence`（扩展，不新建 learning_evidence）

在现有字段基础上新增：
- `evidence_layer`：String(16)，`behavior / process / outcome`；
- `learning_signal`：String(32)，如 `partial_understanding / clear_error / correct_application`；
- `evidence_quality`：String(16)，high/medium/low；
- `source_type`：String(24)，`classroom / course_discussion / private_discussion / assessment`；
- `source_message_id`：FK→messages.id, SET NULL, 可空（现有 source_table/source_id 保留作通用溯源）；
- `assistance_context`：String(16)，`independent / after_hint / paraphrased / agent_generated`；
- `analysis_version`：String(32)。

保留现有 `uq(source_table, source_id, knowledge_point_id)` 幂等约束；**新增字段不改历史行**，由提取版本区分。

### 3.2 `learning_events`（扩展）

- 确保 `classroom_session_id` 在记录事件时实际写入（当前字段存在但无写入点）；
- 新增 `slide_index`（Integer 可空）、`source_kind`（String(16)）。

### 3.3 `conversations`（扩展）

- 新增 `visibility`：String(16)，`private / course / classroom`，默认按现有语义回填（design→private、课堂→classroom、课程讨论→course、其余→private）。**回填规则需在第二轮人工确认**，不靠猜测。

### 3.4 `messages`（不直接改核心字段）

采用 `message_learning_context` 伴随表，避免修改消息写入主路径与前端契约。

---

## 4. 数据关联补全（第二轮实施）

1. 学生↔课程：`course_members`（已有）。
2. 学生↔课堂：`classroom_participants`（已有）。
3. 课堂↔课程：`classroom_sessions.course_id`（已有）。
4. 讨论↔用户：`conversations.created_by` + 伴随表 student_id（补齐）。
5. 消息↔发送者：伴随表 student_id / sender_kind（补齐）。
6. 消息↔课程：伴随表 course_id（补齐）。
7. Agent 交互↔原始消息：`task_executions.user_message_id`（已有）。
8. 证据↔原始消息：`knowledge_evidence.source_message_id`（新增）。
9. 证据↔知识点：`evidence_concept_links`（新增）。
10. 学生状态↔证据：`student_concept_states.state_reason` + evidence_ids（新增）。
11. 分析结果↔版本：`analytics_snapshots.analysis_version/prompt_version/model_version`（新增）。

**无法归属的历史数据**：记录为 `pending`（在伴随表或单独待处理表标记），**不猜测、不强行关联**。

---

## 5. 明确不创建的表（避免重复建设）

| 不创建 | 原因 |
|---|---|
| 教师端学情库 / 学生端学情库 | 任务书明令禁止；共用同一底座 |
| 独立 `concept` 主表 | `knowledge_points` 已承担该职责 |
| 独立 `concept_relationships` | `knowledge_links` 已承担 |
| 复杂知识图谱专项表 | 任务书要求先做稳定 ID + 映射 + 必要关系，不建大图 |
| `learning_trends` 表 | 由 snapshots 时序派生，避免冗余 |
| 题库表 / 在线答题表 | 任务书未要求在线答题；现有测评录入通道足够 |
| 完整 prompt 落库（作为学情功能） | 完整 prompt 未落库属既有设计；如追求"决策可追溯"，以 `analytics_snapshots` 的版本字段而非全量 prompt 覆盖，避免敏感数据膨胀（可在第六轮单独评估） |

---

## 6. 迁移顺序与回滚（第二轮执行原则）

1. **备份**：迁移前对 PostgreSQL 做逻辑备份（`pg_dump`），记录 HEAD。
2. 迁移顺序：伴随表 → 扩展字段（可空，带默认值）→ 关系表 → 状态表 → 快照/建议表。
3. **可回滚**：每个迁移写 `downgrade`，扩展字段均为可空/默认，不删除现有列。
4. 历史回填单独脚本，**先小批量试运行**（第三轮），不随迁移自动全量执行。
5. 迁移后在测试库验证原有 11 个学情 API、课堂与讨论功能无回归。

---

## 7. 数据质量机制

- **去重**：`uq(source_table,source_id,knowledge_point_id)`、`uq_message_learning_context_message`、`uq_student_concept_state`、`uq_evidence_concept`。
- **更新**：新证据新增行 + 状态重算，历史证据不可变。
- **删除/归档**：课程软删不级联证据；课堂 end/archive/soft-delete 已不毁证据（审计确认）；讨论删除保留软引用。
- **版本**：`evidence_extraction_version`（evidence 行）、`analysis_version/prompt_version/model_version`（snapshots）。
