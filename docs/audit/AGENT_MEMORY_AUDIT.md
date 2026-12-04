# AGENT_MEMORY_AUDIT — 记忆与持续进化审计

> 依据：`app/memory/runtime.py`、`app/memory/manager.py`、`app/memory/experience.py`、`app/models/memory.py`、`app/api/routes/{memories,experiences}.py`、`app/agents/discussion.py`

---

## 1. 真实存储分层

| 层 | 真实载体 | 代码 | 说明 |
|---|---|---|---|
| 会话短期状态 | LangGraph `AsyncPostgresSaver` | `memory/runtime.py:35-55` | `thread_id = task:{task_id}`（`discussion.py:1373-1376`），SQLite 模式自动禁用 |
| 长期记忆 | LangGraph `AsyncPostgresStore` | `memory/runtime.py:50-51` | namespace `("agents", agent_id, "memories")`（`manager.py:37-40`） |
| 经验库 | 业务表 `agent_experiences` | `models/memory.py` | 候选 → 已验证 → 可检索 |
| 记忆审计表 | `agent_memories` | `models/memory.py` | 设计为 Store 的元数据快照，当前未作为唯一事实源 |
| 反馈 | `user_feedback` | `models/memory.py` | 可生成经验候选（`experience.py:320`） |

---

## 2. 会话记忆（已实现）

- 每次任务一个 checkpoint thread：`task:{task_id}`。
- 任务停止/失败后 `resume_task()` 复用同一 thread 继续（`task_service.py:90-109`）。
- `DiscussionRunner.run(resume=True)` 会先 `aget_state`，有快照则不重新初始化（`discussion.py:1377-1380`）。
- 局限：只保存 LangGraph 图状态；不是「对话记忆」，对话连续性靠数据库消息表。

---

## 3. Agent 长期记忆（部分实现）

### 真实机制

| 项 | 真实值/行为 |
|---|---|
| 记忆类型 | `episodic / semantic / preference / relationship / candidate_memory`（`manager.py:21-27`） |
| 内容上限 | 300 字（`manager.py:30`） |
| 去重 | 相似度 ≥ 0.85 直接丢弃（`manager.py:29,113-117`） |
| 置信度 → 状态 | `confidence >= 0.7` 为 `active`，否则 `candidate`（`manager.py:28,119-121`） |
| 检索 | 仅 `active`；得分 = 0.65×词面重合 + 0.2×置信度 + 0.15×时效；阈值 0.35；最多 3 条（`manager.py:144-192`；`core/config.py:71-74`） |
| 写入 | 任务结束后后台提取，每个 Agent 最多 3 条（`manager.py:254-287`） |

### 严重缺陷

1. **无用户维度**：`memory_namespace(agent_id)` 只含 Agent（`manager.py:37-40`），`retrieve(agent_id, question)` 不接收 student_id（`discussion.py:631`）。
   - 影响：同一 Agent 的私有记忆实际是「所有用户共享」，学生 A 的偏好/困难会被注入学生 B。
2. **无课程维度**：同一 Agent 的「《商务数据分析》易错点」会污染「《计量经济学》」对话。
3. **无学生个体记忆**：轮次要求「经过证据支持的学习偏好、知识困难和近期目标」没有落地；`preference` 类型存在但没有 student 键。

---

## 4. 经验库（已实现，但粒度不对）

### 真实字段

`agent_experiences`：`agent_id, experience_type, content, source_conversation_id, source_task_id, confidence, validation_status, validation_note, keywords, use_count, last_used_at`（`models/memory.py`）。

### 真实验证逻辑

`evaluate_experience()`（`experience.py:81-122`）检查：
- 真实性（必须有来源）；
- 可复用性（包含可复用做法）；
- 不确定性表述（「我猜」「据说」）；
- 重复（同 Agent 相似度 ≥ 0.85）；
- 风险（试图修改 Prompt/权限/安全规则直接拒绝）。

状态：`candidate / validated / rejected`（`experience.py:34`）；只有 `validated` 会被检索（`experience.py:245`）。

检索：至少 2 个词重合 + 得分 ≥ 0.4，最多 3 条（`experience.py:256-268`）。

### 与目标「教学经验库」的差距

| 目标字段 | 现状 |
|---|---|
| experience_id | ✅ `id` |
| 适用课程 | ❌ 无 course_id |
| 适用知识点 | ❌ 无 knowledge_point_id |
| 问题模式 | ❌ 无 problem_pattern |
| 可能原因 | ❌ 无 cause |
| 推荐教学策略 | ❌ 无 strategy |
| 推荐 Agent | ⚠️ 只有 agent_id（归属者，不是推荐执行者） |
| 验证方法 | ❌ 无 validation_method |
| 来源测试用例 | ❌ 无 test_case_id |
| 验证次数 | ❌ 只有 use_count |
| 适用范围 / 版本 / 审核状态 | ⚠️ 只有 validation_status，无 version/scope |

结论：当前经验库是「Agent 行为经验」，不是「课程教学经验」，无法支撑第五轮要求。

---

## 5. 完全缺失的四类记忆

| 记忆层 | 现状 | 影响 |
|---|---|---|
| 学生个体记忆 | 缺失 | 无法记住「该生反复混淆需求量/需求」 |
| 课程知识记忆 | 由 `knowledge_*` 表承担，但未纳入记忆检索 | 知识与经验割裂 |
| 教学经验记忆（课程/知识点/策略） | 缺失 | 经验无法按课程检索，跨课程会串味 |
| 测试评估记录 | 缺失 | 无评测表、无 trace、无评分、无失败归因 |

---

## 6. 失败归因（未实现）

轮次要求至少 9 类：`wrong_strategy / missing_prerequisite / incorrect_knowledge / poor_explanation / missing_artifact / artifact_invalid / redundant_response / context_loss / wrong_depth`。

代码中不存在：
- 归因枚举；
- 归因写入；
- 归因到经验的闭环。

现有 `stop_reason`（`finish/budget/timeout/...`）只是任务终止原因，不是教学质量归因。

---

## 7. 持续成长闭环（未实现）

目标闭环：真实交互/测试 → 质量评价 → 失败归因 → 候选经验 → 人工审核 → 版本发布 → 回归测试。

现状只有一半：
- ✅ 经验候选提取（`experience.py:361-443`）
- ✅ 人工复核接口（`experience.py:289-308`）
- ❌ 质量评价（无 rubric）
- ❌ 失败归因
- ❌ 版本化（Prompt/模型/Planner/工具/经验/测试集版本均未记录）
- ❌ 回归测试与自动回滚

---

## 8. 可复用模块

| 模块 | 复用方式 |
|---|---|
| `MemoryRuntime`（Checkpointer + Store） | 保留；在 namespace 中加入 `user_id/course_id` |
| `memory_manager._tokens/_similarity/_recency_score` | 直接复用于教学经验检索 |
| `experience_manager.evaluate_experience()` | 扩展为教学经验验证器（增加课程/知识点一致性与证据要求） |
| 人工复核 API 模式 | 复用于教学经验审核 |
| `task_events`（`agent.decision`） | 作为失败归因的事实源（已隐藏不下发前端） |

---

## 9. 审计结论（对第五轮的直接输入）

1. 现有 Store 只能承担「会话/Agent 私有」记忆，**不能**承担学生个体与课程教学经验；后者必须落业务表并带 `user_id/course_id/knowledge_point_id`。
2. 经验库需要独立于 `agent_experiences` 的「教学经验」实体，或在其上增加课程/知识点/策略/验证方法/来源测试用例字段（推荐新增表，避免破坏现有经验逻辑）。
3. 任何经验升级必须满足：多测试用例复现 + 人工审核 + 版本记录；单例成功不得直接 `active`。
4. 记忆检索必须先按 `user_id/course_id` 过滤，再做词面相关度；否则宁可少注入，不可跨用户污染。
