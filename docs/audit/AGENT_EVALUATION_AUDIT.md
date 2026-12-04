# AGENT_EVALUATION_AUDIT — 测试与质量评价审计

> 依据：`backend/tests/*`、`backend/scripts/*`、`app/model/registry.py`、`app/skills/evaluator.py`

---

## 1. 测试规模（真实统计）

统计方式：`Grep "^def test_|^\s+async def test_|^\s+def test_" backend/tests` → **240 处 / 24 个文件**。

| 文件 | test 数 | 主要覆盖 |
|---|---:|---|
| test_tools.py | 50 | 工具权限、Schema、超时、错误、沙箱、文件边界 |
| test_user_system.py | 17 | 注册/登录/会话/角色/邀请 |
| test_file_tools.py | 17 | 文件类工具安全边界 |
| test_discussion.py | 14 | 讨论调度、决策解析、预算收尾、断点恢复 |
| test_skills_p1.py | 13 | Skill 加载/执行/校验 |
| test_skills_domain.py | 12 | 领域 Skill 行为 |
| test_mia_knowledge.py | 12 | Mia 专业知识检索与权限 |
| test_classroom.py | 11 | 课堂会话、参与者、PPT 同步 |
| test_learning.py | 11 | 学习事件、学情统计、权限与审计 |
| test_curriculum_admin.py | 10 | 培养方案上传/解析/确认/发布 |
| test_capability.py | 9 | 三 Agent 能力画像与权限一致性 |
| test_presentations.py | 9 | PPT 上传/解析/渲染 |
| test_tool_batch.py | 7 | 工具并行批次 |
| test_citation.py | 6 | 课堂引用页码门控 |
| test_memory.py | 6 | 长期记忆写入/检索/去重 |
| test_skills_p5.py | 6 | Skill 质量规则 |
| test_business_models.py | 6 | 业务表约束 |
| test_agents.py | 5 | Agent 注册与 Prompt 组成 |
| test_classroom_prompt_injection.py | 4 | 提示注入防护 |
| test_teacher_workspace.py | 4 | 教师工作台（**含 BOM，pytest 收集失败**） |
| test_experience.py | 3 | 经验候选/验证/检索 |
| test_knowledge_center.py | 3 | 知识中心导入与审核 |
| test_system.py | 3 | 健康检查/配置状态 |
| test_events.py | 2 | 事件总线 |

---

## 2. 测试类型判定

| 类型 | 是否存在 | 证据 |
|---|---|---|
| 确定性规则测试 | ✅ | 大量直接函数断言（讨论解析、权限、校验） |
| Mock 模型测试 | ✅ | `test_discussion.py` 使用 fake provider；`test_capability.py` 静态校验 |
| 真实模型集成测试 | ❌ | 测试代码中无真实 DeepSeek 调用；`data/model_capabilities.json` 是历史探测结果 |
| 端到端（浏览器）测试 | ❌ | 无 Playwright/Cypress |
| 前端组件测试 | ❌ | 无 Vitest/Jest 配置 |
| 性能/并发测试 | ❌ | 无压测脚本 |

---

## 3. 如何运行（真实可用命令）

```powershell
cd backend
# 全量会被 BOM 文件与同名脚本阻断，需排除
.\.venv\Scripts\python.exe -m pytest tests -q --ignore=tests/test_teacher_workspace.py
```

已确认的工程问题：

1. `tests/test_teacher_workspace.py` 首字节为 BOM（`U+FEFF`），Python 3.14 直接 `SyntaxError`。
2. `scripts/test_personality.py` 同样含 BOM。
3. `scripts/test_tools.py` 与 `tests/test_tools.py` 同名，从 backend 根目录运行 pytest 会 `import file mismatch`。
4. 未安装 `pytest-timeout`，`--timeout` 参数不可用。

---

## 4. 现有测试能评价什么

| 维度 | 能否评价 | 说明 |
|---|---|---|
| 知识准确性 | ❌ | 没有标准答案/关键点断言 |
| 教学适配性 | ❌ | 没有 rubric |
| 协作质量 | ❌ | 没有「谁该发言/谁不该发言」断言 |
| 学习效果 | ❌ | 没有前后测 |
| 工具真实执行 | ✅ | 工具级测试覆盖真实执行与失败 |
| 权限隔离 | ✅ | 用户/课程/学情权限有专项测试 |
| 调度可运行 | ✅ | 讨论图可跑通（mock 模型） |

---

## 5. 关键缺口

1. **没有测试集**：轮次要求的 60 条结构化用例（case_id/category/expected_*/rubric/actual_*/failure_labels）完全不存在。
2. **没有独立评分者**：`skills/evaluator.py` 只校验 Skill 输出的机器规则（字段/最小条数），不是教学质量评分；且没有「生成者不得作为唯一评分者」的隔离机制。
3. **没有回归基线**：无历史版本成绩、无分类得分、无失败案例 diff。
4. **没有失败归因枚举**，无法把一次失败映射到「先修缺失/策略错误/解释不清」。
5. **测试数据与真实培养方案脱节**：现有测试多数用最小造数（1 门课/1 个知识点），没有用本次上传的 73 门课培养方案做真实规模回归。

---

## 6. 第六轮必须补齐的最小评价体系

### 6.1 测试集 Schema（建议直接落 `backend/evaluation/cases/*.json`）

```json
{
  "case_id": "KP-001",
  "category": "课程知识教学",
  "course_profile": {"course": "高等数学", "chapter": "导数", "knowledge_point": "导数的几何意义"},
  "context": {"student_evidence": [], "ppt_page": null},
  "user_input": "导数的几何意义是什么？",
  "expected_problem_type": "concept_explanation",
  "expected_strategies": ["conceptual_explanation", "graphical_analysis"],
  "expected_prerequisites": ["极限"],
  "expected_knowledge_points": ["导数的几何意义"],
  "expected_agents": ["alex"],
  "expected_artifacts": ["graph_or_analogy"],
  "expected_answer_points": ["切线斜率", "瞬时变化率", "局部线性近似"],
  "forbidden_behaviors": ["把导数说成平均变化率", "编造教材页码"],
  "scoring_rubric": {"knowledge_accuracy": 40, "teaching_fit": 30, "clarity": 20, "no_hallucination": 10},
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

### 6.2 三类评价

1. **规则评价**（确定性）：字段完整性、是否出现禁用行为、是否引用了不存在的页码/来源、Agent 参与是否符合 `expected_agents`、工具调用是否真实。
2. **独立模型评价**：使用与生成 Agent 不同的模型实例/系统提示，按 rubric 打分；不得复用生成者上下文。
3. **人工抽检**：高风险知识错误、先修关系错误、经验升级、重大版本变更必须人工复核。

### 6.3 版本对比

每次变更记录：旧/新总分、分类得分、失败案例 diff、Token、响应时间、工具调用次数；禁止只看平均分。

---

## 7. 审计结论

现有测试体系足以证明「系统能跑、权限正确、工具真实」，但**不足以证明「Agent 变强了」**。第六轮的核心不是增加断言数量，而是建立「结构化用例 + 独立评分 + 失败归因 + 回归基线」四件套，并让它们跑在真实 Harness 上。
