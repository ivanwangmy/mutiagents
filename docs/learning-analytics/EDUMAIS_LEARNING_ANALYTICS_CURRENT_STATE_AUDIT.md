# EduMAIS 学情分析系统——现状审计报告

> 第一轮交付物 1/5。审计日期：2026-12-15。
> 性质：**只读审计**。本轮未修改任何代码、数据库、配置或前端页面。
> 方法：读取真实模型/服务/路由/Agent/前端源码，并对运行中的 PostgreSQL 做一次只读查表核对。

---

## 0. 一句话结论

**当前数据库与后端已经能直接支撑一个"事实统计型"的学情分析 v1，但不能直接支撑任务书要求的"证据可追溯、可判定掌握状态、师生同源、Mia 持续成长"的完整学情分析系统。** 最近的差距不是"从零建库"，而是四类结构性缺口：

1. **学生身份与场景在消息层不可直接归属**（message 无 user_id/course_id/slide，靠多跳软关联）；
2. **没有掌握度状态模型与结果层证据**（现有 verdict 是五值枚举、规则计算，无 `student_concept_states`、无 mastery 数值）；
3. **没有可追溯的分析结果落库**（结论不落表、不挂证据，无法"点击结论看证据"）；
4. **自由讨论默认对教师可见**（`purpose="chat"` 无服务端归属校验），违反"学生私人讨论不默认开放给教师"。

---

## 1. 审计范围与真实技术栈

| 项 | 真实情况 | 证据 |
|---|---|---|
| 数据库 | PostgreSQL（psycopg3 同步方言），配置缺失时回退 SQLite | `backend/.env` `DATABASE_URL=postgresql+psycopg://...`；`app/core/config.py:28` |
| ORM / 迁移 | SQLAlchemy 2.x + Alembic，已应用 23 个迁移，HEAD=`a7b8c9d0e1f2` | `backend/alembic/versions/*.py`；`app/models/__init__.py:1-87` |
| 表数量 | 41 张 ORM 业务表 + `alembic_version` + 6 张 LangGraph 自建表（共 50 张） | 只读查 `pg_tables`（public） |
| 后端框架 | FastAPI，Cookie 会话（DB 存 token SHA-256），无第三方路由 | `app/main.py:74-88`；`app/api/deps.py:25-97` |
| 前端 | React 19 + Vite 8 + TypeScript 7 + Zustand 5 + Tailwind 3，自研极简路由，**无图表库** | `frontend/package.json:13-38`；`src/lib/router.ts:1-48` |
| 异步 | 进程内 `asyncio.create_task`，无 Celery/RQ；Redis 仅做 SSE 跨进程广播 | `app/services/task_service.py:48-91`；`app/events/broker.py:109-198` |
| 缓存 | 无通用数据缓存层 | `config.py:33-35`（`redis_url=""`） |
| 文件 | 本地文件系统，授权根目录白名单 | `config.py:63-71,127-147`；`tools/files/policy.py:28-54` |
| 日志 | 标准 logging → stdout；无全局异常处理器 | `app/core/logging.py:11-30`；`main.py` 无 `add_exception_handler` |

---

## 2. 用户 / 课程 / 权限体系

### 2.1 真实表结构（以代码为准，不假设任务书中的表名）

| 任务书名称 | 真实表名 | 位置 | 关键字段与约束 |
|---|---|---|---|
| users | `users` | `models/organization.py:74-105` | `id, school_id, email, role(String20,默认student), student_no, status, deleted_at`；`role` **无 DB 层枚举约束** |
| courses | `courses` | `models/course.py:26-65` | `id, school_id, major_id, teacher_id, name, status(draft/active/archived), deleted_at`；`uq_course_offering` |
| course_memberships | `course_members` | `models/course.py:68-93` | `course_id, user_id, member_role(默认student), joined_at, left_at`；`uq_course_member(course_id,user_id)`；退课用 `left_at` 不硬删 |
| 邀请码 | `course_invitations` | `models/course.py:96-123` | 只存 SHA-256 哈希 + 前 4 位；有效期 1–30 天、次数 1–500；原子扣次数（防并发超用） |

**角色**：`platform_admin` / `teacher` / `student`，常量在 `app/security/roles.py:5-9`；管理员不能自助提权（`schemas/auth.py:57-59` 限制只能改 teacher/student）。

**教师—课程关系**：建课时 `Course.teacher_id = 当前教师`（`api/routes/courses.py:237-305`）；教师也可凭邀请码成为 member（`member_role="teacher"`）。

**课程删除/归档**：`DELETE /courses/{id}`（`courses.py:365-390`）= 校验无进行中课堂 → `status="archived"` + `deleted_at`（软删）。**归档与软删共用 `deleted_at`，无独立归档时间/操作人字段**。

**关键判定：学情数据以 `course_id + student_id` 为核心是可行的**——`learning_events` 与 `knowledge_evidence` 都以这两列为必填并建了复合索引。任务书"不依赖班级"的要求已满足（本系统根本无"班级"实体，`class_name` 只是课程下字符串字段）。

### 2.2 权限校验现状

- 统一鉴权依赖：`app/api/deps.py`（`get_current_session` / `require_roles` / `require_teacher` 等）。
- 业务级细粒度校验**散落在各 route/service**，未集中：
  - `learning.py:36-69` `_load_course` / `_active_membership` / `_require_owned_course`
  - `learning_evidence_service.py:407-449` `access_allowed` / `require_access`（教师须课程负责人 + 学生在课；同校约束）
  - `courses.py:49-56` `_ensure_owner`
- 学情读取写审计日志：`learning_service.log_access()` → `learning_access_logs`。

---

## 3. 智播课堂与自由讨论数据流

### 3.1 课堂：强关联字段齐备

| 能力 | 结论 | 证据 |
|---|---|---|
| 课堂归属课程 | **能准确识别** | `classroom_sessions.course_id`（FK）`models/classroom.py:39-41` |
| 教师/学生参与 | **能准确识别** | `classroom_participants.user_id, role, joined_at, left_at` `classroom.py:78-105` |
| 翻页事件 | **能准确识别** | `classroom_events.event_type=slide_change/reading_page_changed`，payload 含 slide_index/user_id |
| 课堂软删不毁证据 | **已实现** | `delete_session` 只写 `deleted_at`，不级联消息/证据（`classroom_service.py:677-689`） |
| 学生发言归属课堂 | **只能软关联** | 见 3.3 |

### 3.2 讨论：语义靠字段组合推断

- `conversations` 真实字段（`models/conversation.py:17-51`）：`course_id`、`classroom_session_id`、`purpose`（`chat`/`design`）、`topic`、`created_by`。
  - `purpose="design"`：教师课程设计讨论，**仅创建者可见**（服务端强制 `_guard_design_conversation`）。
  - `course_id=NULL`：通用对话，**不采集学习事件**（`learning_service.py:164-166`）。
  - 课堂对话：`classroom_session_id` 非空，1:1 绑定课堂。
- **没有"私密/公共"显式字段**：学生个人讨论与课程公共讨论都是 `purpose="chat"`，仅靠 `course_id` 是否为空、`topic`、`created_by` 推断。

### 3.3 发言溯源能力（学情分析核心缺口）

`messages` 真实字段（`models/conversation.py:70-92`）：`id, conversation_id, task_id, sender_type(user/agent/system), sender_agent_id, receiver_agent_id, message_type, content, reply_to_message_id, meta, created_at`。

> 注意：字段名为 **`sender_type`**，不存在 `sender_role`（全仓 grep 无匹配）。

| 要识别的信息 | 结论 | 关联路径 / 缺口 |
|---|---|---|
| 发言者是否学生 vs Agent | **能准确识别** | `sender_type`；Agent 身份 `sender_agent_id` |
| 发言时间 | **能准确识别** | `message.created_at` |
| 发言学生 user_id | **缺失（message 上）** | 须经 `message.task_id → task_executions.context_user_id`；无 task_id 的消息完全无身份 |
| 课程 course_id | **只能软关联** | `message.conversation_id → conversations.course_id` |
| 课堂 classroom_session_id | **只能软关联** | 经 conversation；且 `LearningEvent.classroom_session_id` 字段存在但**全仓无写入点** |
| PPT 页码 | **只能软关联** | `message.task_id → task_executions.classroom_context.current_slide_index`（快照）；正文 `[pK]` 仅文本线索 |
| 是否 Agent 内容 | **能准确识别** | `sender_type="agent"`；Agent 发言**不产生 LearningEvent**（结构性排除） |

**结论**：现有数据能支撑"事件级事实统计"，但**不能支撑"每条结论可点击追溯到学生+课程+课堂+页码+原文"**，需要在第二/三轮补齐消息层归属字段与证据落库。

---

## 4. 已有学情资产（关键发现：不是从零开始）

### 4.1 数据库层（已存在）

迁移 `d8e4f5a6b7c9_add_learning_analytics.py` 与 `f3a1c9d2e8b4_add_teaching_knowledge_infrastructure.py` 已建立：

| 表 | 位置 | 作用 |
|---|---|---|
| `learning_events` | `models/learning.py:29-75` | 原始学习行为事件：`event_type`（question/feedback/self_report/quiz_result/homework_result/member_joined）、`source`(user/system)、`evidence`(JSON) |
| `assessments` | `models/learning.py:78-102` | 教师创建的测验/作业，`settings` 为空 JSON 占位（无题库） |
| `assessment_results` | `models/learning.py:105-131` | 教师录入的成绩，`detail` 可按知识点拆分 |
| `learning_access_logs` | `models/learning.py:134-165` | 学情数据访问审计 |
| `knowledge_evidence` | `models/teaching.py:91-131` | 从事件/测评确定性派生的知识点级证据，`uq(source_table,source_id,kp)` 幂等 |
| `learner_preferences` | `models/teaching.py:134-156` | 学生教学偏好 |

**均为确定性规则计算，明确不做掌握度评分**（`learning_service.py:1-9`、`learning_evidence_service.py:1-8`）。

### 4.2 服务与证据层（已存在）

- `app/services/learning_service.py`（855 行）：事件采集、访问审计、`build_student_overview`、`build_course_overview`、保留期清理（730 天）。
- `app/services/learning_evidence_service.py`（472 行）：`CONFIDENCE_RULES`（quiz 0.9 / repeated_incorrect 0.95 / question_contact 0.2 / self_report 0.4）、`VERDICT_LABELS`（`no_evidence/contacted_only/mastery_evidence/struggling/insufficient_evidence`，**五值枚举非分数**）、180 天证据窗口、`refresh_evidence` 幂等派生。
- `evidence` 语义安全：`agents/evidence_semantics.py`、`learning_delivery.py`、`adaptive_routing.py`。

### 4.3 路由与工具（已存在）

- `api/routes/learning.py`：学生 `/learning/me/overview|events|assessments`；教师 `/courses/{id}/learning/overview`、测评录入；管理员访问日志与清理。
- `api/routes/teaching.py:259-297`：`GET /api/teaching/evidence`。
- Agent 工具：`learning_analytics_query`、`learning_evidence_query`（均做登录身份解析 + 课程权限 + 写审计），**Mia 已被显式授权**（`personas/mia.yaml:470-495`）。

### 4.4 前端（已存在）

- `components/learning/LearningInsightsPanel.tsx`（685 行）：教师/学生双视角，测评创建、成绩录入、自述、知识点分布、薄弱点、趋势。
- `pages/CourseInsightsPage.tsx`（路由 `/courses/:id/insights`）、`CourseDetailPage` 的「学情」tab。
- `services/api.ts:549-622` 11 个学情 API；`types/learning.ts` 完整类型。
- 数据诚实性设计原则已写入面板代码（`LearningInsightsPanel.tsx:251-253`）。

### 4.5 Mia 现状

- System prompt `backend/app/agents/prompts/mia.md`（153 行）第六节已明确：三类信号分开、提问次数不等于掌握程度、`data_insufficient` 不推算、**绝不把"没有证据"等同于"不会"**、统计由后端确定性计算。
- 多 Agent 路径会把 `teaching_context`（含证据 verdict）渲染注入；**单 Agent 路径未渲染注入教学上下文**（`task_service.py:188-243`），只靠工具调用取数。
- 记忆：`MemoryManager`/`StudentMemoryManager` 代码存在。代码默认 `checkpointer_backend="sqlite"`（`config.py:29`）会导致 `MemoryRuntime.enabled=False`，**但仓库 `backend/.env` 已显式设置 `CHECKPOINTER_BACKEND=postgres`**，因此**当前实际部署下跨会话记忆是生效的**（`MemoryRuntime.enabled=True`，store 为 `AsyncPostgresStore`）。注意：`agent_memories` SQL 表仍仅定义未使用；记忆走 Postgres Store 而非该表。若 `.env` 丢失回退默认值，记忆会静默失效——部署需保证该配置存在。

---

## 5. 明确回答任务书 12 个必答问题

1. **当前数据库能否直接支撑学情分析？**
   能支撑"事实统计型 v1"（已有 `learning_events`/`knowledge_evidence`/overview API/前端面板）；**不能**直接支撑任务书完整目标（缺掌握状态模型、缺证据可追溯落库、缺三类证据分层、缺跨课程知识关联）。

2. **哪些表需要扩展？**
   `learning_events`（补 `classroom_session_id` 实际写入、`slide_index`、`source_message_id`）、`knowledge_evidence`（补 `learning_signal/evidence_quality/source_type/independent_attempt/analysis_version`、来源 4 分类）、`messages`（补归属快照或新增伴随表）、`conversations`（补 `visibility` 私密标记）、`knowledge_points`（补稳定 ID 与课程映射复用，已基本具备）。

3. **哪些表需要新增？**
   `student_concept_states`（学生×课程×知识点状态）、`learning_evidence`（若要与现有 `knowledge_evidence` 分层，见数据库设计文档决策）、`evidence_concept_links`（一证据多知识点）、`analytics_snapshots`（结论+证据引用+覆盖率+生成时间，支撑可追溯与趋势）、`learning_recommendations`。

4. **是否存在数据关联缺失？**
   是。`message.user_id/course_id/classroom_session_id/slide_index` 均缺失（软关联）；`LearningEvent.classroom_session_id` 字段存在但从不写入；`knowledge_points` 无外键（软引用）；`assessments` 无题库表。

5. **Mia 当前是否具备必要的数据读取能力？**
   具备工具级能力：`learning_analytics_query`/`learning_evidence_query` 已授权且经后端权限校验与审计。跨会话记忆在当前 `.env` 配置下生效（`CHECKPOINTER_BACKEND=postgres`），但依赖该配置，代码默认值为 sqlite 会使其静默失效；单 Agent 路径未自动注入教学上下文。

6. **是否需要新的异步任务？**
   需要"证据提取/状态更新/分析快照生成"三类后台任务。现有 `asyncio.create_task` 可复用，**但无持久队列、任务级失败不自动重试**——需在第二轮评估是否引入轻量持久机制（优先复用现有，不无理由引入 Celery）。

7. **如何保证教师端与学生端使用同一数据？**
   双方已共用 `learning_events`/`knowledge_evidence`/`learning_evidence_service` 与相同 `verdict`/`METRIC_LABELS` 口径；新增状态与快照也必须落同一套表，仅通过权限过滤展示范围。严禁新建教师专用学情库。

8. **如何避免重复提取学习证据？**
   现有 `uq_knowledge_evidence_source(source_table,source_id,knowledge_point_id)` 已实现幂等；新增提取任务必须沿用该唯一键 + 状态重算，禁止新证据覆盖旧证据。

9. **如何保证学情分析可追溯？**
   现状**部分可追溯**：证据有 `source_table/source_id/detail`，访问有 `learning_access_logs`；但**Mia 的分析结论不落库、不挂证据引用**。需新增 `analytics_snapshots`（结论 + evidence_ids + 覆盖率 + 生成时间 + 版本）并在前端实现"点击结论钻取证据"。

10. **如何防止教师看到学生私人讨论？**
    现状**不满足**：`purpose="chat"` 自由讨论后端无归属校验，任何持 ID 者可读（`list_conversations`/`get_conversation`/`list_messages` 只挡 `design`）。必须新增 `visibility` 字段并在所有读取端点强制过滤，且学情聚合只纳入课程授权范围内的证据。

11. **最小可行开发方案是什么？**
    见 `EDUMAIS_LEARNING_ANALYTICS_IMPLEMENTATION_ROADMAP.md`：先补消息归属快照 + 三类证据分层 + `student_concept_states` + `analytics_snapshots` + 私聊隔离，再接现有前端面板升级，最后做 Mia 对话与持续成长。

12. **后续完整开发顺序是什么？**
    严格按六轮提示词推进：本轮审计设计 → 第二轮数据底座 → 第三轮证据提取与状态更新 → 第四轮学生端 → 第五轮教师端 → 第六轮联调验收。

---

## 6. 三个必须强调的原则（用户特别指出）

1. **不要把学习行为等同于学习效果**：现状已有正确边界（提问只记 `question_contact` 0.2、verdict 五值、不打分），但**缺"过程证据"独立保存**——提示后回答、复述 Agent 答案、独立回答目前无字段区分。设计必须新增 `independent_attempt`/`assistance_context` 与来源 4 分类。
2. **分析结果必须可追溯**：必须新增结论落表与证据引用（`analytics_snapshots`），前端实现钻取：涉及学生数、有效证据数、来源课堂/活动、主要错误、覆盖率、生成时间。
3. **Mia 是持续成长的助教**：必须激活跨会话记忆（改 `checkpointer_backend=postgres`）并用 `analytics_snapshots` 的时序对比实现"本次课堂后…有效掌握证据增加"——不是一次性报告生成器。

---

## 7. 未决风险清单（供第二轮决策）

| 风险 | 影响 | 建议 |
|---|---|---|
| `purpose="chat"` 无归属校验 | 隐私违规，教师可见学生私聊 | 第二轮最高优先级修复 |
| message 无 student_id | 证据无法可靠归属 | 加伴随表 `message_learning_context`，写入时快照归属 |
| 记忆默认不生效 | "持续成长"落空 | 配置 `checkpointer_backend=postgres` 或采用 SQL 记忆表 |
| 无掌握状态表 | 无法表达 developing/proficient | 新增 `student_concept_states` + 规则化状态计算 |
| 无全局异常处理器 | 前端可能显示原始错误 | 第二轮补 `@app.exception_handler` |
| 历史数据回填成本高 | 一次性大规模模型调用 | 第三轮先小批量试运行，不未经确认全量回填 |
