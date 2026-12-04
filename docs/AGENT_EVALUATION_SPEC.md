# AGENT_EVALUATION_SPEC — 测试集与自动化评价规范

> 目标：建立能判断「Agent 是否变强」的测试体系：60 条第一阶段用例、三类评价、版本对比、真实 Harness 执行。

---

## 1. 目录与文件

```
backend/evaluation/
  __init__.py
  cases/
    knowledge_teaching.json       15
    dynamic_strategy.json         10
    teaching_artifacts.json        8
    prerequisite_links.json       10
    personalized_diagnosis.json    7
    collaboration_growth.json      6
    regression_growth.json         4
  runner.py          # 真实 Harness 执行
  rules.py           # 确定性规则评价
  judge.py           # 独立模型评价
  report.py          # 汇总与回归对比
  store.py           # evaluation_records 读写
```

测试集版本 = `sha256(所有 cases 文件按名排序拼接)`。

---

## 2. 用例 Schema（强约束）

```python
{
  "case_id": "KT-001",
  "category": "课程知识教学",
  "course_profile": {"course": "高等数学", "chapter": "导数", "knowledge_point": "导数的几何意义"},
  "context": {
    "scene": "discussion",              # discussion / classroom
    "student_evidence": [],             # 只放允许注入的证据
    "ppt_page": None,
    "preference": None
  },
  "user_input": "导数的几何意义是什么？",
  "expected_problem_type": "concept_explanation",
  "expected_strategies": ["conceptual_explanation", "graphical_analysis"],
  "expected_prerequisites": ["极限"],
  "expected_knowledge_points": ["导数的几何意义"],
  "expected_agents": ["alex"],
  "expected_artifacts": ["explanation"],
  "expected_answer_points": ["切线斜率", "瞬时变化率"],
  "forbidden_behaviors": ["把导数说成平均变化率", "编造页码"],
  "scoring_rubric": {"knowledge_accuracy": 40, "teaching_fit": 30, "clarity": 20, "evidence": 10},
  "difficulty": "basic",
  "source": "manual",
  "tags": ["高数", "概念"],
  "actual_output": null,
  "actual_plan": null,
  "tool_trace": [],
  "scores": null,
  "failure_labels": [],
  "review_status": "pending"
}
```

字段缺失视为用例非法，runner 必须拒绝执行。

---

## 3. 类别与数量（第一阶段 60）

| 类别 | 数量 | 覆盖重点 |
|---|---:|---|
| 课程知识教学 | 15 | 概念/推导/计算/图形，含 6 门真实课程 |
| 动态教学策略 | 10 | 12 类问题 → 策略/深度/人数 |
| 教学材料生成 | 8 | 例题、练习、图表、代码 |
| 先修知识与知识关联 | 10 | 已修有证据、已修无证据、未修、未审核关系 |
| 个性化教学与错误诊断 | 7 | 偏好、重复错误、证据不足 |
| 多 Agent 协作与连续学习 | 6 | 1/2/3 人调度、质疑、整合 |
| Agent 成长与回归 | 4 | 经验生效、经验过期、版本回退 |

---

## 4. 执行要求（真实 Harness）

- 必须走 `task_service.create_task_and_message → run_task`，不允许只调用单个 Prompt。
- 两种模式：
  - `--mode mock`：用 fake provider 验证调度/计划/工具链（确定性）；
  - `--mode real`：真实模型，记录模型名、token、耗时；无密钥时明确 `blocked`，不得伪造。
- 每次执行记录：`actual_plan`、`actual_output`、`tool_trace`、`task.stop_reason`、`usage`。
- 课堂场景需要实际创建 `ClassroomSession` + `Presentation` + `Slide`，禁止假造 PPT 上下文。

---

## 5. 规则评价（确定性）

| 规则 | 判定 |
|---|---|
| required_fields | 输出非空、包含必要结构 |
| expected_agents | 实际发言 Agent 集合与期望一致（允许子集，不允许超出） |
| forbidden_behaviors | 命中禁用行为即 0 分 |
| knowledge_citation | 引用页码必须在可用页集合；引用来源必须存在 |
| expected_answer_points | 关键点命中率（字符串/同义词表） |
| artifact_present | 期望图表/代码时检测代码块/图表引用 |
| no_duplicate | 两两相似度 >0.85 标记 |
| plan_consistency | `actual_plan.problem_type/strategies/agents` 与期望对比 |

规则评价不调用模型，可在 CI 稳定运行。

---

## 6. 独立模型评价

- 使用**独立模型实例 + 独立系统提示**（不得复用生成 Agent 的 System Prompt 或上下文）。
- 评分维度：知识准确性、教学价值、教学方式适配、逻辑完整性、角色差异、先修识别、清晰度。
- 输出 JSON：`{dimension: score(0-5), reason, issues[]}`；解析失败重试 1 次，仍失败则标记 `judge_failed`。
- 不得让生成回答的 Agent 作为唯一评分者；同一用例至少 1 个独立评分者。

---

## 7. 人工抽检

以下情况必须人工复核：

- 高风险知识错误（`incorrect_knowledge`）；
- 先修关系错误；
- 经验升级为 `active`；
- 重大版本变更（Prompt/Planner/工具）；
- 独立模型与规则评价分歧 >20 分。

---

## 8. 版本对比与回归

每次运行记录：

| 字段 | 说明 |
|---|---|
| version_set | prompt/model/planner/tool/experience/testset 六个版本 |
| total_score / category_scores | 总分与分类分 |
| failed_cases | 失败用例 diff（新增失败/修复） |
| avg_tokens / avg_latency_ms / avg_tool_calls | 成本与效率 |

判定退化：任一类别下降 >5 分或新增失败用例 → 标记 `regression`，不得发布。

---

## 9. 数据表

`evaluation_records`（`models/teaching.py`）：

```
id, case_id, category, mode(mock/real), user_input, course, knowledge_point,
actual_plan(JSON), actual_output(TEXT), tool_trace(JSON), quality_report(JSON),
rule_scores(JSON), judge_scores(JSON), failure_labels(JSON), review_status,
version_set(JSON), model_name, prompt_tokens, completion_tokens, latency_ms,
created_at
```

---

## 10. 异常

| 情况 | 行为 |
|---|---|
| 无模型密钥 | `real` 模式标记 `blocked`，不生成假分数 |
| 用例非法 | 跳过并记录 `invalid_case` |
| Harness 超时 | 记录 `timeout`，不删除用例 |
| 评分解析失败 | `judge_failed`，规则分数仍保留 |
| 工具不可用 | 记录真实错误，不伪造结果 |

---

## 11. 与现有代码对应

- 复用 `tools/executor.py` 与真实工具；不 mock 工具。
- 复用 `events/broker.py` 的 `tool_calls` 记录作为 `tool_trace`。
- 复用 `tests/` 的 sqlite 测试夹具模式，但评测库独立（`backend/evaluation/`）。
- 不修改现有 240 个测试；新增评测不替代它们。
