# AGENT_IMPLEMENTATION_ROADMAP — 开发顺序、依赖与风险

> 前置：`docs/audit/*` 审计完成、`docs/AGENT_INTELLIGENCE_ARCHITECTURE.md` 等设计文档定稿。
> 原则：小步交付、每轮可回滚、每轮必须有真实测试证据。

---

## 1. 阶段总览

| 轮次 | 主题 | 交付物 | 依赖 |
|---|---|---|---|
| R3 | 课程知识体系与教学上下文 | 模型/迁移/服务/API/工具/测试 + `COURSE_KNOWLEDGE_IMPLEMENTATION_REPORT.md` | R1/R2 |
| R4 | Teaching Planner 与三 Agent 协作 | Planner、图改造、Prompt、测试 + `TEACHING_PLANNER_IMPLEMENTATION_REPORT.md` | R3 |
| R5 | 教学工具、五层记忆、经验库 | 工具、记忆表、经验生命周期、归因 + `AGENT_MEMORY_EVOLUTION_REPORT.md` | R3/R4 |
| R6 | 测试体系与自动化评价 | 60 用例、评价器、回归 + 3 份报告 | R4/R5 |
| R7 | 联调与验收 | 八场景、性能、`AGENT_INTELLIGENCE_2_ACCEPTANCE_REPORT.md` | R3–R6 |

---

## 2. R3 详细任务

| # | 任务 | 文件 | 验收 |
|---|---|---|---|
| 3.1 | 新增 `CourseProfile` / `KnowledgeEvidence` / `LearnerPreference` / `TeachingExperience` / `EvaluationRecord` 模型 | `app/models/teaching.py`、`models/__init__.py` | `Base.metadata` 包含全部表 |
| 3.2 | 扩展 `KnowledgePoint`（difficulty/importance/cognitive_level）与 `KnowledgeLink`（confidence/scope/version）；`CurriculumPrerequisite`（status/confidence/evidence）；`TaskExecution`（teaching_context/teaching_plan/quality_report） | `models/knowledge.py`、`curriculum.py`、`task.py` | 迁移可升级/降级 |
| 3.3 | Alembic 迁移 + 回填 `knowledge_points.course_id` | `alembic/versions/*` | SQLite/Postgres 均可执行；回填有断言 |
| 3.4 | 课程画像服务（含完整性计算、确定性推导） | `services/course_profile_service.py` | 单测覆盖 9 字段与 completeness |
| 3.5 | 知识图谱服务（先修/后续/关联/跨课程，approved_only） | `services/knowledge_graph_service.py` | candidate 不可进入诊断 |
| 3.6 | 掌握证据服务（事件→证据、置信度、verdict） | `services/learning_evidence_service.py` | 6 种 verdict 全覆盖 |
| 3.7 | 教学上下文装配 + 权限过滤 + 裁剪 | `services/teaching_context.py` | 跨用户拒绝、裁剪保留关键字段 |
| 3.8 | 修复 `learning_service._match_knowledge_point` 的课程映射 | `services/learning_service.py` | 导入知识点可被提问命中 |
| 3.9 | 新工具：course_profile_query / prerequisite_query / learning_evidence_query | `tools/builtin/course_knowledge.py`、`tools/registry.py` | 权限差异化生效 |
| 3.10 | API：画像、图谱、证据 | `api/routes/knowledge.py` 等 | 权限测试通过 |
| 3.11 | 测试（10 个场景，见 R3 提示词 §七） | `tests/test_teaching_knowledge.py` | 全绿 |

**R3 完成标准**：迁移成功；现有数据兼容；新增接口通过测试；上下文装配正确；无虚构关系；有真实代码与测试证据。

---

## 3. R4 详细任务

| # | 任务 | 文件 | 验收 |
|---|---|---|---|
| 4.1 | `TeachingPlan` 数据结构 + 规则分类（12 类） | `services/teaching_planner.py` | 12 类各 ≥1 用例 |
| 4.2 | 深度/偏好/策略/工具/质量检查规划 | 同上 | 8 策略、4 深度、偏好冲突 |
| 4.3 | 先修诊断（6 状态） | 同上 + `knowledge_graph_service` | 不把缺证据当「不会」 |
| 4.4 | Agent 动态选择（1/2/3 人） | 同上 | 只从参与者中选 |
| 4.5 | `task_service` 构建上下文与计划并持久化 | `services/task_service.py` | 恢复任务复用快照 |
| 4.6 | `DiscussionRunner` 接入计划：候选调度、差异化上下文、跳过非候选 | `agents/discussion.py` | 只派 1 人时不出现其他消息 |
| 4.7 | `finalize`：质量检查 + 最终整合 | `agents/discussion.py`、`services/answer_synthesis.py` | 整合不新增事实 |
| 4.8 | Prompt 升级（Alex 推导/校验；Mia 课程连接；Ethan 障碍识别） | `agents/prompts/*.md`、`personas/*.yaml` | `test_capability` 同步更新 |
| 4.9 | 事件：`teaching_plan_ready` / `agent_skipped` / `quality_check_completed` | `events/broker.py` | 内部事件不下发 |
| 4.10 | 测试（12 个真实问题 + 场景） | `tests/test_teaching_planner.py`、`tests/test_orchestration.py` | 全绿 |

**R4 完成标准**：计划可解释、可复现；三 Agent 可缺席；整合与质量检查真实执行；报告齐全。

---

## 4. R5 详细任务

| # | 任务 | 文件 |
|---|---|---|
| 5.1 | 教学工具：例题/练习生成、公式校验、答案质量检查 | `tools/builtin/teaching.py` |
| 5.2 | 工具 Schema/权限/日志/错误/可测试性 | 同上 + `personas/*.yaml` |
| 5.3 | 学生个体记忆表与服务 | `models/teaching.py`、`services/learner_memory_service.py` |
| 5.4 | 教学经验库与生命周期 | `services/teaching_experience_service.py` |
| 5.5 | 失败归因（9 类）与经验候选生成 | `services/failure_attribution.py` |
| 5.6 | 版本记录与回滚 | `services/version_registry.py` |
| 5.7 | 测试（隔离、过期、低置信度、不可自改配置） | `tests/test_teaching_memory.py` |

---

## 5. R6 详细任务

| # | 任务 | 文件 |
|---|---|---|
| 6.1 | 60 条用例（7 类，含真实课程） | `backend/evaluation/cases/*.json` |
| 6.2 | 规则评价器 | `evaluation/rules.py` |
| 6.3 | 独立模型评价器 | `evaluation/judge.py` |
| 6.4 | 真实 Harness runner（mock/real 双模式） | `evaluation/runner.py` |
| 6.5 | 回归对比与报告 | `evaluation/report.py` |
| 6.6 | 三份报告 | `docs/AGENT_TEST_CASES.md`、`AGENT_EVALUATION_IMPLEMENTATION_REPORT.md`、`AGENT_REGRESSION_REPORT.md` |

---

## 6. R7 详细任务

| # | 任务 |
|---|---|
| 7.1 | 八场景端到端（高数/微观/计量/Python/跨课程/偏好/诊断/权限） |
| 7.2 | 性能：响应时间、Token、调用次数、SSE 恢复、并发 |
| 7.3 | 验收报告与未完成/风险清单 |

---

## 7. 依赖关系

```
R3 模型/迁移
  ├── R3 服务 ── R3 工具/API ── R3 测试
  └── R4 Planner ── R4 Runner 改造 ── R4 测试
                        └── R5 工具/记忆/经验 ── R6 评测 ── R7 验收
```

不可并行项：R3 迁移必须先于所有服务；R4 Planner 必须先于 Runner 改造；R6 必须在 R4/R5 稳定后。

---

## 8. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| 迁移破坏现有数据 | 高 | 只加列/加表；回填用可重入 SQL；先本地 SQLite + Postgres 双跑 |
| Prompt 改动破坏既有测试 | 中 | 同步更新 `test_capability`；保留原能力字段 |
| 上下文过长挤占预算 | 高 | 最小必要 + 裁剪优先级 + `teaching_context` token 上限 |
| 知识点数据不足 | 高 | `unknown` 兜底；不编造；先支持课程级 + 手工知识点级 |
| 真实模型评测不可用 | 中 | mock 模式保证确定性；real 模式记录 `blocked`，不伪造 |
| 经验污染 | 高 | 课程/知识点过滤 + 人工审核 + 版本回滚 |
| 前端展示与后端不一致 | 中 | 只通过真实事件与 REST 展示；不新增前端假状态 |

---

## 9. 每轮交付纪律

1. 先写测试再改代码（至少覆盖新增公开函数）。
2. 每轮结束运行：`pytest tests -q --ignore=tests/test_teacher_workspace.py`（R3 起修复 BOM 后不再需要 ignore）。
3. 每轮必须给出：改了哪些文件、迁移如何执行、测试结果、已知限制。
4. 不删除失败测试；不伪造通过；不把未验证经验升级。
