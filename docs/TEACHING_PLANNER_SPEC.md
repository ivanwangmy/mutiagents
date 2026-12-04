# TEACHING_PLANNER_SPEC — 教学决策模块规范

> Teaching Planner 不是 Agent：无独立人格、不直接面向用户、不生成教学正文。
> 输出严格结构化 `TeachingPlan`，供 `DiscussionRunner` 调度与 Agent 上下文注入使用。

---

## 1. 输入 / 输出

**输入**：`TeachingContext`（已做权限与最小必要裁剪）+ 用户问题 + 会话参与者。

**输出**：

```python
@dataclass(slots=True)
class TeachingPlan:
    plan_id: str
    problem_type: str                 # 12 类之一
    teaching_goal: str                # understand / apply / analyze / transfer / diagnose / practice
    depth: str                        # intuitive / basic / deep / transfer
    knowledge_points: list[str]       # point_id
    prerequisite_diagnosis: list[dict]
    strategies: list[str]             # 8 类策略，按优先级
    agents: list[dict]                # [{agent_id, role, focus, reason}]
    tools: dict[str, list[str]]       # agent_id -> tool names
    quality_checks: list[str]
    synthesis: dict                   # {required, agent_id, reason}
    preference_applied: dict
    fallback: bool
    warnings: list[str]
    created_at: str
```

持久化：`task_executions.teaching_plan`（JSON）；内部事件 `teaching_plan_ready`（默认不下发前端）。

---

## 2. 问题分类（12 类）

| problem_type | 触发规则（确定性，按优先级） |
|---|---|
| `learning_diagnosis` | 「我哪里不会/为什么总错/薄弱/诊断/学情」 |
| `review_practice` | 「复习/练习/出题/巩固/刷题」 |
| `ppt_classroom_question` | 课堂场景且问题指向当前页（含「这页/PPT/第 K 页」） |
| `code_practice` | 「代码/编程/Python/实现/运行/报错」 |
| `derivation_proof` | 「推导/证明/公式怎么来/矩阵求导」 |
| `calculation` | 含数字 + 计算/求解/等于多少/最优解 |
| `graphical_analysis` | 「图形/图像/曲线/斜率/面积/画图」 |
| `data_analysis` | 「数据分析/统计方法/回归/显著性/描述统计」 |
| `case_analysis` | 「案例/企业/消费者/市场情境」 |
| `argumentation` | 「是否/应该/观点/论证/评价/利弊」 |
| `cross_course_transfer` | 出现两门课程名或「和…的联系/迁移」 |
| `concept_explanation` | 兜底：是什么/为什么/区别/含义 |

规则命中多个时按上表顺序取首个；全部未命中 → `concept_explanation`。

---

## 3. 教学目标与深度

### 3.1 目标

| problem_type | teaching_goal |
|---|---|
| concept_explanation / ppt_classroom_question | understand |
| derivation_proof / calculation | understand→apply（按深度） |
| graphical_analysis / case_analysis | analyze |
| code_practice / data_analysis | apply |
| argumentation / cross_course_transfer | analyze / transfer |
| learning_diagnosis | diagnose |
| review_practice | practice |

### 3.2 深度判定

| depth | 条件 |
|---|---|
| `intuitive` | 用户要求「通俗/直观/先讲概念」；或证据显示先修缺口明显 |
| `basic` | 默认 |
| `deep` | 「推导/证明/深入/为什么成立/严格」；或课程画像标记为难点 |
| `transfer` | 跨课程迁移、综合应用、比较多个理论 |

### 3.3 偏好覆盖（用户显式优先）

| 偏好 | 影响 |
|---|---|
| 先讲概念 | strategies 首位 `conceptual_explanation`，depth ≤ basic |
| 结合例题 | 插入 `worked_example` |
| 结合图形 | 插入 `graphical_analysis` |
| 结合案例 | 插入 `case_based_learning` |
| 结合代码 | 插入 `code_experiment` |
| 逐步推导 | 插入 `derivation_proof` + `socratic_guidance` |
| 先给提示 | `socratic_guidance` 优先；禁止在首轮给出完整答案 |
| 直接给完整答案 | 允许完整答案；仍须保证准确性 |

偏好不得降低准确性：若偏好与问题类型冲突（如「只要提示」但用户问的是事实核验），保留偏好但在计划中标注 `preference_conflict`。

---

## 4. 先修知识诊断

### 4.1 输入

- 目标知识点（`knowledge_points`）
- `KnowledgeLink(status=approved, relation_type=prerequisite)` 的先修链（深度 2）
- 课程级 `CurriculumPrerequisite(status=approved)`
- 学生 `KnowledgeEvidence` 聚合
- 课程修读记录（`CourseMember` + `Course.curriculum_course_id`）

### 4.2 判定表

| 先修证据 | diagnosis | 教学动作 |
|---|---|---|
| 有正确测评证据（confidence ≥ 0.85） | `sufficient` | 一句带过，不重复讲 |
| 只有修读记录，无知识点证据 | `insufficient_evidence` | 简短确认理解，不判定「不会」 |
| 有 2 次以上错误 / 最近一次错误 | `struggling` | 先补先修，再讲目标 |
| 未修读先修课程，且无证据 | `missing` | 明确提示先修补齐路径 |
| 关系未审核（candidate） | `unverified_relation` | 仅提示「可能相关」，不作诊断 |
| 无任何数据 | `unknown` | 不输出掌握判断 |

### 4.3 禁止

- 不得把 `missing` 直接等同于「学生不会」；
- 不得用「提问过该知识点」推断掌握；
- 不得使用其他学生的证据。

---

## 5. 策略选择（8 类）

| strategy | 适用 | 主要执行 Agent |
|---|---|---|
| `conceptual_explanation` | 概念/区别/定义 | Alex |
| `derivation_proof` | 推导/证明 | Alex |
| `worked_example` | 计算/应用 | Alex + Mia |
| `graphical_analysis` | 图形/几何意义 | Alex（Mia 补数据） |
| `case_based_learning` | 案例/情境 | Ethan（质疑）+ Mia（框架） |
| `code_experiment` | 代码/数据 | Mia |
| `data_analysis` | 统计方法/数据结论 | Mia + Alex（校验） |
| `socratic_guidance` | 先给提示/诊断/复习 | Mia + Ethan |

策略组合规则：首位为主策略；最多 3 个；`socratic_guidance` 与「先给提示」偏好同时出现时置顶。

---

## 6. Agent 动态调度

### 6.1 候选规则（硬约束）

- 只从会话参与者中选择（`conversation.selected_agent_ids`）。
- 计划不能新增参与者。
- 至少 1 人，最多 3 人。

### 6.2 选择矩阵

| problem_type | Alex | Mia | Ethan |
|---|---|---|---|
| concept_explanation | 主 | 先修/证据需要时 | 存在误区或用户要求质疑时 |
| derivation_proof | 主 | 先修不足时 | depth=deep 时可选 |
| calculation | 主 | 先修/证据需要时 | 一般不参与 |
| graphical_analysis | 主 | 需要数据/图表时 | 可选（提出直观疑问） |
| case_analysis | 可选（理论框架） | 主（分析框架） | 主（学生视角质疑） |
| code_practice | 可选（正确性校验） | 主 | 一般不参与 |
| data_analysis | 可选（统计校验） | 主 | 可选 |
| argumentation | 主 | 可选（结构） | 主（反例） |
| cross_course_transfer | 可选 | 主（关系） | 可选（类比） |
| learning_diagnosis | 可选（知识核验） | 主 | 可选（学习者感受） |
| review_practice | 可选（例题） | 主（路径/练习） | 可选 |
| ppt_classroom_question | 主（讲解当前页） | 需要课程关联时 | 可选 |

### 6.3 参与人数控制

- 默认 1–2 人；只有 `argumentation / case_analysis / cross_course_transfer` 允许 3 人。
- 用户明确要求「只要提示」→ 仅 Mia（+Ethan 可选）。
- 问题为纯知识事实 → 仅 Alex。

### 6.4 Agent 角色与侧重

```json
{"agent_id":"alex","role":"primary_explainer","focus":["定义","成立条件","推导"],"reason":"概念解释类问题由教师主讲"}
```

---

## 7. 工具选择

按 Agent 真实权限过滤（`tool_permission_manager.tools_for`），计划只建议、不越权：

| 场景 | 建议工具 |
|---|---|
| 知识事实 | Alex: knowledge_retrieval；Mia: major_knowledge_search |
| 计算/推导 | calculator / python_sandbox / statistics |
| 图形 | data_visualization |
| 代码 | python_sandbox |
| 学情 | learning_analytics_query |
| 课程/先修 | **新增** course_profile_query / prerequisite_query / learning_evidence_query |

---

## 8. 质量检查规划

| check | 触发 | 执行 |
|---|---|---|
| `knowledge_citation` | 涉及知识点事实 | 规则：必须出现来源或标注为模型解释 |
| `prerequisite_mentioned` | diagnosis=struggling/missing | 规则：回答必须提到先修 |
| `no_duplicate` | ≥2 Agent 发言 | 规则：相似度 > 0.85 判定重复 |
| `answer_points` | 测试用例提供 expected_answer_points | 规则 + 独立模型 |
| `artifact_required` | 策略含 graphical/code | 规则：必须有图表或代码 |
| `depth_match` | 偏好/计划指定深度 | 独立模型 |
| `no_hallucination` | 全部 | 规则：不得引用不存在的页码/来源 |

检查失败不删除回答，而是记录 `quality_issues` 并在整合阶段提示修正。

---

## 9. 最终答案整合

| 条件 | 行为 |
|---|---|
| 仅 1 位 Agent 发言 | 直接使用该发言，不额外整合 |
| ≥2 位发言且计划 `synthesis.required` | 指定整合者（理论→Alex；学习/应用→Mia）生成最终答案，保留分歧 |
| 整合模型调用失败 | 保留原始发言 + 系统说明，不伪造整合 |

整合 Prompt 必须：只使用本轮真实发言与工具结果；标注「共识 / 分歧 / 待补充」；不得引入新事实。

---

## 10. 异常与回退

| 异常 | 回退 |
|---|---|
| 上下文缺失 | 计划 `warnings+=["context_limited"]`，策略退化为通用 |
| 知识点为空 | `needs_retrieval=true`，Mia 首轮必须先检索 |
| 规则无法分类 | `concept_explanation` + `fallback=true` |
| Planner 抛错 | 整体回退到旧调度（参与者轮转），记录 `planner_fallback` |
| 计划只含 1 人但参与者 >1 | 其余 Agent 不发言，事件中说明「本轮未参与」 |

---

## 11. 测试

1. 12 类问题分类各 ≥1 例。
2. 8 类策略选择正确，组合 ≤3。
3. 深度 4 档与偏好冲突处理。
4. 先修诊断 6 种状态（含未审核关系）。
5. 只派 1 人 / 2 人 / 3 人三种调度。
6. 整合答案包含共识与分歧，且不新增事实。
7. Planner 异常回退可用。
8. 相同输入计划稳定（可复现）。

---

## 12. 与现有代码对应

| 现有 | 改造 |
|---|---|
| `agents/discussion.py:dispatch` | 读取 `plan.agents` 顺序 |
| `agents/discussion.py:pick_opening` | 保留为 Planner 不可用时的回退 |
| `agents/discussion.py:_request_messages` | 注入计划摘要 + 本 Agent 上下文 |
| `services/task_service.py` | 构建上下文后调用 Planner |
| `task_executions` | 新增 `teaching_plan` |
