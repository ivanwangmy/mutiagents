# EduMAIS 学情分析系统——目标架构设计

> 第一轮交付物 2/5。设计日期：2026-12-15。
> 前置：`EDUMAIS_LEARNING_ANALYTICS_CURRENT_STATE_AUDIT.md`。本轮只设计，不改代码/数据库。
> 本设计严格基于现有系统，复用已有学情 v1 资产，不推翻、不重复建设。

---

## 1. 设计原则（不可动摇）

1. **单一数据底座**：教师端与学生端共用同一套 `learning_evidence` 及聚合状态；不存在教师库/学生库两份学情数据。
2. **事实与解释分离**：后端确定性计算事实与统计；Mia 只解释证据、识别困难、生成建议，**不自行打分、不编造历史**。
3. **行为 ≠ 过程 ≠ 结果**：行为数据（发言/提问/参与）、过程证据（独立/提示后/复述）、结果证据（测评/正确应用）三层分开保存与展示。
4. **可追溯**：每条学情结论都能钻取到证据、来源课堂/活动、错误类型、覆盖率与生成时间。
5. **权限在后端**：所有过滤由后端基于认证身份 + 课程归属完成，前端不传 `student_id`，Mia 不绕过工具权限。
6. **持续成长**：以快照时序 + 跨会话记忆实现长期助教，而非一次性报告。
7. **沿用现有技术栈**：PostgreSQL + SQLAlchemy + Alembic + FastAPI + 进程内 asyncio + Zustand/React，不无理由引入新框架/新库。

---

## 2. 总体分层架构

```
┌─────────────────────────────────────────────────────────────────┐
│ 原始学习数据层（已有 + 补齐归属）                                  │
│  messages / classroom_sessions / classroom_events / discussions   │
│  task_executions(classroom_context) / learning_events(已有)        │
│  assessments / assessment_results(已有) / learner_preferences(已有)│
└───────────────────────────┬─────────────────────────────────────┘
                            │ 归属快照 + 事件采集（第二轮）
┌───────────────────────────▼─────────────────────────────────────┐
│ 统一学习证据层（核心，单一）                                       │
│  learning_evidence（三类分层：行为/过程/结果）                      │
│  evidence_concept_links（一证据多知识点）                          │
│  knowledge_concepts / course_concepts / concept_relationships      │
└───────────────────────────┬─────────────────────────────────────┘
                            │ 状态计算（第三轮，规则化）
┌───────────────────────────▼─────────────────────────────────────┐
│ 学情状态与结果层                                                   │
│  student_concept_states（学生×课程×知识点状态）                     │
│  student_learning_analytics / course_learning_analytics            │
│  learning_trends / learning_recommendations                        │
│  analytics_snapshots（结论+证据+覆盖率+时间+版本）→ 可追溯与成长    │
└───────────────────────────┬─────────────────────────────────────┘
                            │ Mia 解释（工具取数，权限在后端）
┌───────────────────────────▼─────────────────────────────────────┐
│ 分析与对话层                                                       │
│  learning_analytics_query / learning_evidence_query（已有）         │
│  Mia 学情对话（单课程/跨课程）+ 教学建议                            │
│  跨会话记忆（需激活 postgres checkpointer / student memory）       │
└───────────────────────────┬─────────────────────────────────────┘
                            │ 权限视图
┌───────────────────────────▼─────────────────────────────────────┐
│ 权限视图层                                                         │
│  学生：个人单课程 / 跨课程（仅本人）                                │
│  教师：课程整体聚合 + 授权范围匿名证据（默认不含私人讨论）          │
│  管理员：访问审计与合规                                             │
└─────────────────────────────────────────────────────────────────┘
```

**职责边界**：
- 数据库：保存事实、证据、状态、快照；不产生解释。
- 后端：权限过滤、聚合、状态计算、任务管理、审计。
- Mia：理解证据、识别困难、给建议；所有数据经工具从后端取得。

---

## 3. 三类证据分层（落实"行为≠效果"）

用户强调的第一原则要求分别保存行为数据、过程证据、结果证据。目标设计如下：

| 层 | 保存内容 | 落表 | 可信度含义 |
|---|---|---|---|
| **行为数据** | 发言、提问、翻页、参与、自述 | `learning_events`（已有）+ 消息归属快照 | 只证明"发生过交互"，**不代表掌握** |
| **过程证据** | 独立回答 / 提示后回答 / 复述答案 / 追问后修正 | `learning_evidence.evidence_layer='process'`，含 `assistance_context` | 反映"如何得出"，独立回答权重大，复述权重低 |
| **结果证据** | 测评得分、正确应用、可核对结论 | `assessment_results`（已有）+ `learning_evidence.evidence_layer='outcome'` | 客观结果，权重最高 |

**来源 4 分类（第三轮提取时判定）**：
`independent`（独立）/ `after_hint`（提示后）/ `paraphrased`（复述 Agent）/ `agent_generated`（Agent 自己生成，不记为学生证据）。

现有 `learning_evidence_service` 的 `CONFIDENCE_RULES` 与 verdict 五值枚举保留，作为规则引擎的输入；新增字段是**扩展而非替换**，保证 V1 统计口径不回退。

---

## 4. 核心数据流设计

### 4.1 实时证据流（课堂/讨论 → 证据 → 状态）

```
学生发言 (messages)
   │  写入时由后端快照归属：student_id / course_id / classroom_session_id / slide_index
   ▼
message_learning_context（新增伴随表，含 source_kind 4 分类）
   │  异步证据提取任务（第三轮，幂等，失败可查）
   ▼
learning_evidence（三类分层 + evidence_concept_links）
   │  规则化状态计算（不一次错误定薄弱、不一次正确定掌握）
   ▼
student_concept_states（emerging/developing/proficient/needs_support/not_assessed）
   │  快照落库
   ▼
analytics_snapshots（结论 + evidence_ids + coverage + generated_at + version）
```

### 4.2 分析查询流（页面/Mia → 后端 → 视图）

```
前端页面 / Mia 工具调用
   │  后端从认证身份解析 student_id（前端不传他人 ID）
   ▼
权限层：本人 / 课程负责人 / 管理员 + 讨论可见性过滤
   ▼
聚合服务：优先读已有 analytics_snapshots（无新证据不重复调模型）
   ▼
学生视图 / 教师视图（同数据，不同展示范围）
```

### 4.3 持续成长流

- 学生端：`analytics_snapshots` 按时间累积，Mia 对话时检索"上次同类困难"，实现"你上次在…也遇到过类似问题"。
- 教师端：对比本次课堂与上次快照，输出"有效掌握证据增加/预算约束条件仍是集中困难"。
- 依赖：激活 `checkpointer_backend=postgres`（否则 `MemoryRuntime` 不启动），或采用 SQL 学生记忆表做稳定长期存储。**第二轮必须做配置决策**。

---

## 5. 与现有资产的衔接决策

| 现有资产 | 决策 | 理由 |
|---|---|---|
| `learning_events` / `knowledge_evidence` / 两个 overview 服务 | **保留并扩展** | 已是确定性事实层与证据层，口径正确，不推翻 |
| `learning_analytics_query` / `learning_evidence_query` 工具 | **保留并复用** | Mia 已授权、已做权限与审计，无需重建 |
| `LearningInsightsPanel` / `CourseInsightsPage` / 11 个 API | **保留并升级** | 已有真实数据面板与诚实性设计，第二轮在此之上扩展钻取 |
| Mia prompt 第六节学情口径 | **保留并增强** | 已有正确边界，第三轮补来源归因与历史连贯表述 |
| `knowledge_points` / `knowledge_links` | **复用为 concept 体系** | 已有稳定 ID、课程映射、关系与审核状态；不新建概念图谱 |
| `assessments` / `assessment_results` | **复用为结果证据** | 已有录入通道；不建题库（任务书未要求在线答题） |
| `agent_memories` 表（空壳） | **不依赖**；改用 Store/SQL 方案 | 该表仅定义未使用，作为长期记忆不可靠 |

---

## 6. 权限视图设计（摘要，详见 PERMISSION_DESIGN）

- **学生**：仅本人单课程/跨课程学情与证据；跨课程只汇总有权访问的课程。
- **教师**：仅负责课程的整体聚合；默认不含学生私人讨论；典型回答匿名化；小样本（人数过少）不展示可识别个体信息。
- **Mia**：只能通过工具在后端权限内取数；prompt 注入不能越权；结论不泄露无权限记录。
- **管理员**：访问审计与保留期清理，不默认看学生个体内容。

最高优先级修复：`conversations` 增加 `visibility`（private/course/classroom），所有读取端点强制过滤，堵住 `purpose="chat"` 默认对教师可见的缺口。

---

## 7. 可追溯设计（落实第二原则）

每条 `analytics_snapshots` 至少含：
`snapshot_id, scope(student/course), student_id?, course_id, conclusion_text, evidence_ids[], concept_ids[], student_count, evidence_count, coverage_rate, main_error_types[], source_classrooms[], source_activities[], generated_at, analysis_version, prompt_version?, model_version?`。

前端钻取交互：点击结论 → 证据列表（每条可跳原始消息/课堂/页码）→ 覆盖与错误分布 → 生成元信息。**没有足够证据时显示"数据不足"，不生成结论**。

---

## 8. 非功能设计

- **性能**：优先读快照；仅在有新证据或用户主动刷新时重算；聚合走 `(course_id, student_id, occurred_at)` 已有索引。
- **成本**：证据提取异步批处理；避免每次开页面重读全部历史；模型调用仅用于解释与建议，不用于计数/打分。
- **异常**：结果不足/知识点无法匹配/模型失败均有明确状态，前端显示空状态或错误态，不暴露原始 JSON。
- **兼容**：课程软删、课堂归档、讨论归档均不破坏历史证据；不改动现有智播课堂与自由讨论功能。

---

## 9. 架构验收映射（对应任务书最终验收九条）

| 验收项 | 架构保障 |
|---|---|
| 数据真实 | 全部事实来自真实事件/测评，禁止 mock |
| 证据可追溯 | `analytics_snapshots` + `evidence_ids` + 前端钻取 |
| 分析有依据 | 后端确定性统计 + Mia 只解释；状态规则化 |
| 权限正确 | 后端身份解析 + 讨论可见性过滤 + 访问审计 |
| 师生同源 | 共用 `learning_evidence` 与状态表 |
| Mia 理解证据 | 工具取数 + 教学上下文注入 + prompt 口径 |
| 持续更新 | 新证据触发状态重算与快照；记忆/快照时序 |
| 异常处理 | 明确状态机 + 空状态 + 全局异常处理器 |
| 不影响现有 | 复用现有资产，增量扩展，不改课堂/讨论主流程 |
