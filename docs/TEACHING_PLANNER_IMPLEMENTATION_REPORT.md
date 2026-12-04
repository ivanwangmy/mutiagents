# TEACHING_PLANNER_IMPLEMENTATION_REPORT（第四轮）

> 范围：Teaching Planner、三 Agent 动态协作、finalize 质量检查与最终答案整合。
> 环境：真实 PostgreSQL + 真实 DeepSeek API + 真实 LangGraph / 工具链，未使用前端定时器伪造状态。
> 结论：12 个真实问题全部 `completed`，计划驱动调度、差异化上下文、最终整合与质量报告均按预期落库；期间发现并修复 1 个真实缺陷（分类兜底误触发调度回退）。

---

## 1. TeachingPlan 结构

`app/services/teaching_planner.py` 中的 `TeachingPlan`（dataclass，`to_dict()` 直接落库）：

| 字段 | 说明 |
|---|---|
| `plan_id` | 由问题、参与者、偏好、知识点、场景哈希生成，相同输入可复现 |
| `problem_type` | 12 类问题之一 |
| `teaching_goal` | `understand / apply / analyze / transfer / diagnose / practice` |
| `depth` | `intuitive / basic / deep / transfer` |
| `knowledge_points` | 命中的知识点 id（未命中时为空并告警） |
| `prerequisite_diagnosis` | 先修诊断列表（点、关系、状态、置信度、理由） |
| `strategies` | 最多 3 个策略，首位为主策略 |
| `agents` | `[{agent_id, role, focus, reason}]`，只从会话参与者中选 |
| `tools` | `agent_id -> 建议工具名`，仅建议、不越权 |
| `quality_checks` | 需要执行的质量检查名 |
| `synthesis` | `{required, agent_id, reason}` |
| `preference_applied` | 偏好样式、标签、冲突标记、`first_round=hint_only/full` |
| `fallback` | 分类规则未命中关键词（仍正常调度） |
| `scheduler_fallback` | Planner 异常、必须回退旧调度（二者不可混用） |
| `warnings` | `knowledge_points_unidentified / context_limited / course_profile_limited / preference_conflict / preference_depth_capped / no_agent_available` |
| `created_at` | UTC ISO 时间 |

持久化与事件：`task_executions.teaching_plan`（JSON，恢复任务复用快照）、内部事件 `teaching_plan_ready`（前端不可见，见 `HIDDEN_EVENT_TYPES`）。

---

## 2. 教学策略选择逻辑

1. **分类（确定性、按优先级）**：学习诊断 → 复习练习 → PPT 课堂问题（仅课堂场景且指向当前页）→ 代码实践 → 推导证明 → 计算（需含数字）→ 图形分析 → 数据分析 → 案例分析 → 观点论证 → 跨课程迁移 → 概念解释；全部未命中归入概念解释并置 `fallback=true`。
2. **目标**：概念/PPT → understand；推导/计算在 deep/transfer 时升为 apply；图形/案例/论证 → analyze；代码/数据 → apply；跨课程 → transfer；诊断 → diagnose；复习 → practice。
3. **深度**：含「推导/证明/深入/严格/本质」或命中课程难点 → deep；跨课程迁移或「综合应用」→ transfer；「通俗/直观/先讲概念」或存在重复错误证据 → intuitive；其余 basic。`concept_first` 偏好会把 deep/transfer 压到 basic 并记录 `preference_depth_capped`。
4. **策略**：问题类型给出基础组合，偏好策略前置后去重、截断至 3 个。示例：推导 → `derivation_proof + conceptual_explanation`；案例 → `case_based_learning + socratic_guidance`；诊断 → `socratic_guidance + worked_example`。
5. **偏好**：「先给提示」→ `socratic_guidance` 置顶且 `first_round=hint_only`；「完整答案」不改变策略但允许完整正文；与事实核验冲突时保留偏好并标记 `preference_conflict`。

真实运行验证：12 题中 11 题为 `basic`、1 题为 `deep`（OLS 推导），策略与问题类型一一对应，无越界组合。

---

## 3. 先修知识诊断逻辑

输入：已审核 `KnowledgeLink(prerequisite)`、未审核候选关系、`KnowledgeEvidence` 聚合、学生已修读课程（`CourseMember`）；`enrolled_course_ids=None` 表示无法确认修读记录。

| 条件 | 状态 | 教学动作 |
|---|---|---|
| 关系未审核 | `unverified_relation` | 只提示「可能相关」，不作诊断 |
| 存在重复错误证据 | `struggling` | 先补先修再讲目标 |
| 正确证据且置信度 ≥ 0.85 | `sufficient` | 一句带过 |
| 正确证据但置信度不足 | `insufficient_evidence` | 简短确认理解 |
| 有修读记录、无知识点证据 | `insufficient_evidence` | 不判定已掌握 |
| 未修读先修课程且无证据 | `missing` | 提示补齐先修路径 |
| 无修读信息且无证据 | `unknown` | 不输出任何掌握判断 |

硬约束：缺少证据不等于「不会」；不引用其他学生证据；未审核关系不进入事实。`insufficient_evidence / missing / struggling / unverified_relation` 会触发 `prerequisite_mentioned` 质量检查与 Mia 参与。

---

## 4. 三 Agent 动态调度

- 候选只来自 `conversation.selected_agent_ids`，计划不得新增参与者；默认 1–2 人，仅观点论证、案例分析、跨课程迁移允许 3 人。
- 选择矩阵要点：概念 → Alex（先修缺口/知识点未识别补 Mia，误区或用户要求质疑补 Ethan）；推导 → Alex（deep 补 Ethan）；计算/图形 → Alex（必要时 Mia）；案例 → Mia 主 + Ethan 质疑（deep 补 Alex）；代码/数据 → Mia（deep 补 Alex 校验）；论证 → Alex + Ethan（transfer 补 Mia）；跨课程/诊断/复习 → Mia 主，按需补 Alex/Ethan；PPT 课堂问题 → Alex（需课程关联补 Mia）。
- 「先给提示」→ 仅 Mia（deep 时加 Ethan），首轮禁止公布完整答案。
- 角色与侧重：`primary_explainer / knowledge_connector / learning_guide / correctness_checker / student_perspective`，每人输出 `focus` 与 `reason`。
- 真实运行：1 人（数据/提示场景）、2 人（概念/推导/案例/诊断）、3 人被计划排除（每轮 `agent_skipped` 1 次）均出现；Q12 只保留两名参与者时计划稳定为 `[alex, mia]`，未引入 Ethan。

---

## 5. Agent Prompt 改动

- `prompts/alex.md`：新增「按教学计划调整讲解方式」——按深度/策略决定讲解形式，先修诊断只认后端证据，分工外内容不越界，知识事实必须标注来源或声明为模型解释。
- `prompts/mia.md`：新增「课程知识体系与教学计划」——明确 `course_profile_query / knowledge_graph_query / learning_evidence_query` 的使用边界、学生/教师学情权限、先修口径（缺证据不说「不会」）、按分工补位、`hint_only` 时只给提示。
- `prompts/ethan.md`：新增「学生视角的深度参与」——要求指出具体卡点、提反例、检查解释可复述性、跨课程类比，禁止只做重复性提问。
- persona YAML 未改（工具授权已在第三轮完成），避免权限漂移。

---

## 6. Harness 与 LangGraph 改动

```
START → dispatch ─┬→ agent_turn → dispatch
                  └→ finalize → END
```

- `dispatch`：存在计划时只按 `plan.agents` 推进；规则未命中（`fallback=true`）不阻断调度；仅 `scheduler_fallback` 才退回旧的参与度轮转。
- `agent_turn`：注入公共计划摘要（类型/目标/深度/策略/分工/偏好约束）与 `render_for_agent` 差异化上下文（Alex：定义与先修；Mia：画像/关系/学情/经验；Ethan：误区/卡点/反例）。计划外 `active_agent` 会被重新路由，绝不发言。
- `finalize`：规则质量检查 + 必要时最终整合；`finalized` 标记防恢复重复执行。
- 质量检查：`knowledge_citation`（来源标记）、`prerequisite_mentioned`（仅 struggling/missing 先修名）、`no_duplicate`（相似度 > 0.85）、`artifact_required`（代码/图表）、`no_hallucination`（`[pN]` 页码白名单）；`depth_match` 因需独立模型评价而显式标记 `skipped`，不伪造结论。
- 整合：≥2 人真实发言且 `synthesis.required` 时，由计划指定 Agent 输出「结论 / 依据 / 仍存分歧 / 下一步」；只允许使用本轮发言，失败发内部 `synthesis_failed`，不生成伪结论。
- 事件：`teaching_plan_ready / agent_skipped / quality_check_completed / synthesis_failed` 内部；`synthesis_completed / agent_message / agent_challenge` 公开。
- 数据：新增 `task_executions.quality_report`（迁移 `b8c1d4e7f2a9`，已在真实库执行）。

---

## 7. 工具调用记录（真实执行）

计划建议工具（只建议，实际执行仍受权限与次数限制）：

| 场景 | 建议工具 |
|---|---|
| 概念/推导 | Alex `knowledge_retrieval`（推导加 `calculator`）；Mia `course_profile_query` + `knowledge_graph_query` |
| 数据分析 | Mia `statistics` + `course_profile_query` |
| 学习诊断 | Mia `learning_evidence_query` + `learning_analytics_query`；Alex `knowledge_retrieval` |
| 案例 | Mia `major_knowledge_search` + `course_profile_query` |

真实工具事件（`task_events`）：Q02/Q09/Q10 各 2 次调用（`knowledge_graph_query`、`course_profile_query`）、Q06/Q11 各 2 次（`statistics`、`course_profile_query`），每个调用均产生 `tool_call_started / tool_call_completed / agent_tool_call / tool_completed` 四类事件，无伪造。其余场景 Agent 未调用工具（知识库未匹配时选择直接声明边界）。

---

## 8. 测试结果

### 8.1 单元与集成测试

| 套件 | 结果 |
|---|---|
| `test_teaching_planner_rules.py`（12 分类 / 深度 / 策略 / 偏好 / 可复现） | 通过 |
| `test_teaching_planner_scheduling.py`（6 状态诊断 / 1-3 人调度 / 工具 / 检查 / 回退） | 通过 |
| `test_teaching_plan_orchestration.py`（计划调度 / 非参与者丢弃 / 事件隐藏 / 兜底语义） | 通过 |
| `test_quality_finalize.py`（规则检查 / 整合成功与失败 / 跳过语义） | 通过 |
| 组合运行（含 `test_discussion.py`、`test_classroom_task_wiring.py`） | **195 passed** |
| 最终回归（capability / agents / teaching_knowledge / prompt_injection） | **28 passed** |

### 8.2 端到端真实运行（12 题）

| # | 问题 | 计划类型/深度 | 计划参与者 | 消息数 | 耗时 | 质量 |
|---|---|---|---|---|---|---|
| 1 | 导数几何意义 | concept/basic | alex, mia | 3 | 10.8s | 0 issue |
| 2 | 需求与需求量区别 | concept/basic | alex, mia | 3 | 10.1s | 0 issue（2 次工具） |
| 3 | OLS 矩阵公式推导 | derivation/deep | alex, ethan | 5 | 18.5s | 0 issue（含 1 次 CHALLENGE） |
| 4 | Python 循环 vs 函数 | concept/basic | alex, mia | 3 | 9.7s | 0 issue |
| 5 | 消费者行为案例 | case/basic | mia, ethan | 5 | 16.4s | 0 issue（含 1 次 CHALLENGE） |
| 6 | 统计方法选择 | data/basic | mia | 1 | 4.4s | 无需整合（2 次工具） |
| 7 | 均值/中位数反复混淆 | diagnosis/basic | mia, alex | 3 | 9.9s | 0 issue |
| 8 | 只给提示 | concept/basic | mia | 1 | 4.1s | `hint_only` 生效 |
| 9 | 完整讲解 | concept/basic | alex, mia | 3 | 35.4s | 0 issue |
| 10 | 无课程上下文 | concept/basic | alex, mia | 3 | 12.0s | `context_limited` 告警 |
| 11 | 先修证据不足 | data/basic | mia | 1 | 6.5s | 未判定「不会」 |
| 12 | 两 Agent 协作（对照 Q1） | concept/basic | alex, mia | 3 | 9.1s | 未引入 Ethan |

所有任务 `status=completed`，`agent_skipped` 仅在计划排除参与者时出现；Q12 无跳过事件。原始数据见 `backend/data/r4_e2e/summary.json`。

---

## 9. 运行中发现并修复的问题

**分类兜底误伤调度（真实缺陷）**：`fallback=true` 原被同时当作「分类未命中」与「Planner 失败」使用，导致 Q8/Q9 计划虽可用仍退回旧轮转。修复方式：新增独立 `scheduler_fallback`，调度只认该字段；并补充回归测试 `test_rule_fallback_still_follows_plan`。

- 修复前：Q8 三人轮流发言 9 条消息、27.8s、`budget_wrap_up`；Q9 8 条消息、32.5s。
- 修复后：Q8 仅 Mia 1 条（4.1s）；Q9 按计划 alex+mia 3 条（35.4s，含整合）。

同时将 Q12 改为「同一问题、两名参与者」的对照实验，验证计划不会引入第三人。

---

## 10. 已知限制

1. **知识点匹配未命中**：12 题均为跨课程或非本课程知识点，真实库仅绑定《商务数据分析》一门课且画像为 `draft`（完整度 0.222），因此每题均出现 `knowledge_points_unidentified`，`prerequisite_diagnosis` 为空；先修 6 状态逻辑由单元测试覆盖，尚未在真实数据上触发 `struggling/missing`。
2. **质量检查覆盖有限**：`depth_match` 需独立模型评价，当前显式 `skipped`；`knowledge_citation` 因无知识点未触发；`no_hallucination` 仅在课堂课件白名单存在时执行。
3. **相似度阈值**：`no_duplicate` 使用 `difflib` 字符级相似度（>0.85），对短文本判定偏保守，可能漏判语义重复。
4. **单 Agent 任务**：仍生成并落库计划用于审计，但单 Agent 执行路径不注入计划正文。
5. **工具建议不等于实际调用**：计划只给出候选工具，是否调用由 Agent 决策与权限管理器共同决定；本次真实运行中 6/12 题发生了工具调用。
6. **测试数据留存**：E2E 在真实库创建了 `R4E2E-*` 前缀会话（含 3 个重跑副本），未自动清理，可按前缀安全删除。
7. **模型侧不确定性**：同一计划的发言长度与是否质疑随模型波动；质量报告只记录可复核规则结果，不代表答案教学质量评分。

---

## 11. 相关文件

| 类型 | 文件 |
|---|---|
| Planner | `backend/app/services/teaching_planner.py` |
| 质量检查 | `backend/app/services/quality_checker.py` |
| 编排 | `backend/app/agents/discussion.py` |
| 上下文 | `backend/app/services/teaching_context.py` |
| 任务装配 | `backend/app/services/task_service.py` |
| 事件过滤 | `backend/app/api/routes/conversations.py` |
| 数据模型/迁移 | `backend/app/models/task.py`、`alembic/versions/b8c1d4e7f2a9_add_task_quality_report.py` |
| Prompt | `backend/app/agents/prompts/{alex,mia,ethan}.md` |
| 测试 | `backend/tests/test_teaching_planner_rules.py`、`test_teaching_planner_scheduling.py`、`test_teaching_plan_orchestration.py`、`test_quality_finalize.py` |
| 实测数据 | `backend/data/r4_e2e/summary.json` |
