# AGENT_MEMORY_EVOLUTION_REPORT（第五轮）

> 范围：知识工具补齐、教学工具、五层记忆、结构化教学经验库、失败归因与版本追溯。
> 环境：真实 PostgreSQL + 真实 DeepSeek API + 真实 LangGraph Checkpointer / Store，未使用前端定时器或伪造工具结果。
> 结论：新增能力全部接入真实链路并通过定向测试；真实端到端运行发现的主要问题是**课程知识数据不足**，不是代码链路失败。

---

## 1. 交付概览

| 阶段 | 交付 | 状态 |
|---|---|---|
| S1 | 相关课程查询、学习资源查询、`calculator` 结果校验 | 完成 |
| S2 | `exercise_generate` 真实模型出题、`answer_quality_check` 规则检查 | 完成 |
| S3 | 学生个体记忆、课程知识记忆层、五层记忆接口 | 完成 |
| S4 | 教学经验结构化字段、验证记录、生命周期与检索过滤 | 完成 |
| S5 | 9 类失败归因、测试评估记录、能力版本快照与人工回滚方案 | 完成 |
| S6 | 真实 DeepSeek 端到端验证 + 本报告 | 完成 |

真实库迁移：

```
b8c1d4e7f2a9 → d4e5f6a7b8c9（教学经验生命周期）
             → e5f6a7b8c9d0（评估记录与版本快照）
```

---

## 2. 工具能力

工具总数 27。新增或扩展：

| 工具 | 说明 | 授权 |
|---|---|---|
| `course_relation_query` | 已审核培养方案先修/后续课程 + 已审核知识点关系 | Mia |
| `learning_resource_query` | catalog / search / knowledge_point 三种资源查询 | Mia |
| `exercise_generate` | 先检索已审核资料，再由真实模型出题，强制标注来源 | Alex、Mia |
| `answer_quality_check` | 来源、先修、重复、产出、页码规则检查，不做教学评分 | Alex、Mia |
| `calculator` | 新增 `expected` / `tolerance` 结果校验 | 原有授权不变 |

### 2.1 真实调用结果

| 调用 | 结果 |
|---|---|
| `course_relation_query` | 返回 2 门已审核先修课程：数字经济数据库原理、概率论与数理统计 B |
| `learning_resource_query` catalog | 1 个已审核来源，75 个章节 |
| `learning_resource_query` search「数据分析能力」 | 1 条结果，页码 14，相关度 0.5229 |
| `learning_resource_query` knowledge_point | 1 条片段，页码 14 |
| `exercise_generate` | `generated=true`，1 道题，来源 `s1`，页码 14，模型 `deepseek-flash`，用量 288 / 166 tokens |
| `answer_quality_check` 生成答案 | 0 issue；`artifact_required` 因不适用返回 skipped |
| `answer_quality_check` 受控缺来源样本 | 1 个 issue：`knowledge_citation_missing` |

真实生成的题目是：

> 根据《经济学（智能商务）2024 版本科培养方案》，课程“商务数据分析”的课程编号、课程类别、学分、总学时和建议修读学期分别是什么？

**这说明工具链路真实可用，但也暴露了当前知识库只有培养方案元数据，没有课程教学内容**；模型只能基于现有片段出“信息提取题”，无法生成有教学深度的专业题。

---

## 3. 五层记忆

| 层 | 真实运行结果 |
|---|---|
| 会话记忆 | Postgres Checkpointer 可用；真实任务产生 `task_started / agent_message / task_completed` 等事件 |
| 学生个体记忆 | 真实 Store 写入 1 条偏好记忆，按学生检索命中；用其他用户检索返回 0 条 |
| 课程知识记忆 | 真实课程画像为 draft（完整度 0.222），1 个已审核知识点，1 个已审核资源来源 |
| 教学经验记忆 | 生命周期验证通过，只有 active 经验会进入检索 |
| 测试评估记录 | 本次运行写入 2 条评测记录，`evaluation` 层读取到 2 条 |

学生记忆写入时强制带证据；检索时再次校验学校、课程、学生三重范围，其他用户查询结果为 0。

---

## 4. 教学经验库

真实运行按完整生命周期执行：

| 步骤 | 结果 |
|---|---|
| 创建候选 | `candidate` |
| 人工审核 | `validated` |
| 第 1 个用例通过 | 验证次数 1 |
| 重复提交同一用例 | `created=false`，次数仍为 1 |
| 第 2 个不同用例通过 | 验证次数 2 |
| 人工升级 | `active` |
| 检索 active 经验 | 命中该经验 |
| 人工废弃 | `deprecated` |
| 再次检索 | 不再命中 |

结论：单个用例成功不能升级 active；重复 case 不重复计数；过期/废弃经验不会进入教学上下文。

---

## 5. 失败归因与评估记录

### 5.1 9 类归因

`knowledge_error`、`retrieval_miss`、`planning_error`、`agent_selection_error`、`tool_error`、`memory_error`、`collaboration_error`、`format_error`、`budget_or_latency`。

所有建议均带：

```json
{"requires_human_review": true, "auto_apply": false}
```

系统不会自动修改 Prompt、人格或 Agent 权限。

### 5.2 真实任务评估

真实任务 `status=completed`、`stop_reason=finish`、质量检查 0 issue，但教学计划出现：

- `knowledge_points_unidentified`
- `course_profile_limited`

归因结果：`retrieval_miss`。因此该评估记录 `passed=false`。

这里的 `passed` 语义是「没有发现已知失败风险」，不是「任务没有完成」。任务本身正常完成，但知识覆盖不足被保留为失败风险，避免把“完成”误认为“合格”。

### 5.3 受控失败样本

使用真实质量检查器检查一段没有来源标记的回答，得到 1 个 `knowledge_citation_missing`，归因为 `format_error`，并自动生成一条 **candidate** 经验：

- `candidate_status=candidate`
- `source_case_id` 指向评估用例
- 不自动升级 active

---

## 6. 版本追溯

真实版本快照包含 6 个组件：

| 组件 | 内容 |
|---|---|
| `prompts` | Alex / Mia / Ethan 的 Prompt 哈希与原文 |
| `models` | 各 Agent 模型、温度、最大输出 |
| `planner` | Planner 版本 |
| `tools` | 27 个工具的名称、版本、参数 schema 哈希 |
| `experience` | 经验总数、active 数、最近更新时间 |
| `test_set` | 测试集版本 |

本次快照哈希：`167f97336ed7130f3e822824f4f208255a7849d44721ea3f6a3e3aa54e7306d6`。

回滚方案：

- 返回旧快照的完整 Prompt 原文与组件哈希；
- `auto_apply=false`；
- `requires_human_review=true`；
- 系统不会自动覆盖 Prompt 或 Agent 配置。

---

## 7. Agent 端到端运行

| 指标 | 结果 |
|---|---|
| 任务状态 | `completed` |
| 停止原因 | `finish` |
| 耗时 | 5.72s |
| Agent 消息 | 1 条 |
| 实际发言 Agent | Mia |
| 模型调用 | 2 次 |
| Token | 33211 prompt / 952 completion |
| 计划类型/深度 | `data_analysis / basic` |
| 计划参与者 | `[mia]` |
| 计划告警 | `knowledge_points_unidentified`、`course_profile_limited` |
| 工具调用 | 3 次：`course_profile_query`、`learning_resource_query`、`major_knowledge_search` |
| 真实事件 | `tool_call_started/completed` 各 3 次，`agent_tool_call` 3 次，`quality_check_completed` 1 次 |

Alex 与 Ethan 被计划排除，产生 `agent_skipped`；没有伪造三人同时思考或发言。

需要如实说明：本次 Agent **没有主动调用 `exercise_generate`**，而是选择了知识查询工具；`exercise_generate` 的成功结果来自同环境的直接真实调用验证。

---

## 8. 发现的问题与风险

1. **课程知识数据严重不足**  
   真实库只有培养方案元数据，没有课程教材、课件或课程专属资料；课程画像为 draft（0.222），已审核知识点仅 1 个。  
   直接后果：Planner 无法识别知识点，出题只能停留在课程信息提取层面，评估归因出现 `retrieval_miss`。

2. **知识覆盖不足会传导到计划与评估**  
   计划告警 `knowledge_points_unidentified`、`course_profile_limited` 被归因为检索未命中，而不是模型能力问题。

3. **Agent 工具选择与预期存在差距**  
   问题中明确要求“结合真实资料”，Agent 使用了知识查询工具，但没有调用出题工具。该行为是真实模型决策，未做人工干预；后续可通过 Prompt 与工具描述继续优化。

4. **引用质量检查是关键词规则**  
   `knowledge_citation` 通过“来源/页/知识库/培养方案/教材/资料/模型解释”等标记判断；受控失败样本必须避开这些词才会触发。它不能替代事实核验。

5. **工具内模型 token 未计入任务预算**  
   `exercise_generate` 的真实调用消耗 288 / 166 tokens，当前只写入工具返回的 `usage`，未计入任务级 token 预算。

6. **`passed` 与 `completed` 语义不同**  
   任务可以正常完成，但因检索不足被标记 `passed=false`；报表与前端展示需要明确区分这两个概念。

7. **本次未触发多 Agent 协作**  
   当前问题被 Planner 分配给 Mia 单人执行；三人协作、质疑与整合由第四轮和单元测试覆盖，本次真实运行没有重复验证。

---

## 9. 测试结果

| 范围 | 结果 |
|---|---|
| S1 知识工具定向 | 89 passed |
| S2 教学工具定向 + 人格/知识回归 | 69 + 24 passed |
| S3 记忆/讨论回归 | 32 passed |
| S4 经验生命周期/上下文回归 | 48 passed |
| S5 归因/评估/记忆定向 + 教学回归 | 26 + 95 passed |
| 真实 E2E | 成功，7.97s，0 代码异常 |

真实 E2E 使用 `backend/scripts/r5_e2e.py`，输出：

`backend/data/r5_e2e/summary.json`

所有 `R5E2E-` 前缀的会话、评估、快照、经验与验证记录已清理；复查结果为 0 行。学生测试记忆也已删除。

---

## 10. 相关文件

| 类型 | 文件 |
|---|---|
| 知识工具 | `backend/app/tools/builtin/course_relation_query.py`、`learning_resource_query.py`、`knowledge_access.py` |
| 教学工具 | `backend/app/tools/builtin/exercise_generate.py`、`answer_quality_check.py` |
| 学生记忆 | `backend/app/memory/student.py` |
| 五层记忆 | `backend/app/memory/layers.py` |
| 经验生命周期 | `backend/app/services/teaching_experience_service.py` |
| 失败归因 | `backend/app/services/failure_attribution.py` |
| 评估与版本 | `backend/app/services/evaluation_service.py`、`backend/app/models/evaluation.py` |
| 课堂接入 | `backend/app/agents/discussion.py`、`backend/app/services/task_service.py`、`backend/app/services/teaching_context.py` |
| 迁移 | `backend/alembic/versions/d4e5f6a7b8c9_add_teaching_experience_lifecycle.py`、`e5f6a7b8c9d0_add_evaluation_records.py` |
| 真实运行脚本 | `backend/scripts/r5_e2e.py` |
| 原始数据 | `backend/data/r5_e2e/summary.json` |

---

## 11. 结论

第五轮代码链路已全部接通并在真实环境运行：

- 知识工具能返回真实培养方案先修关系与资源；
- 真实模型能在资料约束下出题并标注来源与页码；
- 学生记忆按学校/课程/学生隔离，且有证据约束；
- 经验必须经过两次不同用例验证与人工确认才能 active；
- 失败可被规则归因并转为候选经验；
- 版本快照可追溯，回滚只提供人工方案，不自动修改 Prompt。

当前最主要的阻塞不是实现，而是**真实课程知识库内容不足**。下一步应优先上传并审核课程教材/课件、补齐知识点与课程画像，再用同一脚本复跑，观察 `retrieval_miss` 是否下降、例题是否从“信息提取”升级为真正的专业知识题。
