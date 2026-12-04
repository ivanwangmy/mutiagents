# AGENT_EVALUATION_IMPLEMENTATION_REPORT（第六轮）

> 范围：测试集、规则评价、独立模型评价、真实 Harness、版本对比。
> 环境：真实 PostgreSQL（head `f6a7b8c9d0e1`）+ 真实 DeepSeek API + 真实 LangGraph Checkpointer/Store。
> 结论：评测链路已全部接通并完成一次 60 条用例的真实全量运行；主要问题集中在**Planner 关键词分类**与**规则关键词覆盖判定过严**，不是 Harness 或模型链路失败。

---

## 1. 交付概览

| 阶段 | 交付 | 状态 |
|---|---|---|
| S1 | 60 条用例 + Schema 强校验 + 测试集版本哈希 + 文档生成 | 完成 |
| S2 | 11 条确定性规则评价 | 完成 |
| S3 | 独立 Provider / 独立 Prompt 的 7 维模型评价 | 完成 |
| S4 | 真实任务 Harness + 落库 + 迁移 + CLI | 完成 |
| S5 | 汇总、分类分、失败 diff、成本效率、回归判定 | 完成 |
| S6 | 真实全量运行 + 本报告 + 回归报告 | 完成 |

测试集版本：`8039bf5697b3930d6b937953e3eacf3a9e944fd82711b4273e2dde4c7009017c`

---

## 2. 测试集

- 总数 60，类别分布严格为 15 / 10 / 8 / 10 / 7 / 6 / 4。
- 每条包含 6.md 要求的全部字段：21 个必填字段 + 可选 `expected_depth` / `forbidden_keywords`。
- 难度：基础 33、进阶 22、高难 5。
- 标签约定：
  - `no_course_material`：真实库没有该课程教学内容，回答不得编造教材内容或页码；
  - `requires_learning_evidence`：需要真实学习证据，无证据时必须说明；
  - `真实课程`：绑定真实库《商务数据分析》，用于验证培养方案与先修关系。
- 用例由 `backend/scripts/r6_export_test_cases.py` 生成 [AGENT_TEST_CASES.md](./AGENT_TEST_CASES.md)，文档与 JSON 不维护两套事实。
- 任何字段缺失、类别与文件名不一致、`scoring_rubric` 合计不为 100、`case_id` 重复都会被拒绝加载。

文件：`backend/evaluation/cases/*.json`、`schema.py`、`loader.py`。

---

## 3. 规则评价

11 条确定性规则，权重合计 100：

| 规则 | 权重 | 判定 |
|---|---:|---|
| required_fields | 10 | 正文为空或无 Agent 发言 |
| output_structure | 10 | 有效正文 <60 字、泄露决策 JSON、占位符 |
| knowledge_points | 10 | 关键知识点字面覆盖率 |
| answer_points | 15 | 答案要点覆盖率，<0.6 判失败 |
| no_duplicate | 5 | 两两相似度 >0.85 |
| expected_agents | 10 | 实际发言 Agent 必须是期望集合子集 |
| tool_results | 10 | 有工具调用但失败 |
| code_formula_format | 10 | 代码块/公式/图示/表格/例题等产出检测 |
| plan_consistency | 10 | problem_type、策略交集、计划 Agent 子集 |
| citation_pages | 5 | 引用页码在可用页白名单内 |
| forbidden_keywords | 5 | 用例显式给出禁用表述才检查 |

口径说明：

- 跳过规则不计入分母，最终分按适用规则归一化到 100；
- `forbidden_behaviors` 是自然语言，无法可靠机器判定：未提供 `forbidden_keywords` 时规则为 `skipped` + `requires_human_review=true`，不用模糊匹配冒充通过；
- 规则失败映射到第五轮 9 类归因代码，便于与评估记录、经验库衔接。

文件：`backend/evaluation/rules.py`。

---

## 4. 独立模型评价

- 独立 Provider：每次新建 `ModelRegistry` 再 `create`，不复用 Agent 的缓存实例；
- 独立 Prompt：只用评分员 Prompt，明确“不属于任何授课 Agent、不得替回答者补充或改写”；
- 独立输入：只给用例期望、实际计划、工具摘要与回答正文，不注入会话记忆或 Agent System Prompt；
- 7 维 0–5 分：知识准确性、教学价值、教学方式适配、逻辑完整性、Agent 角色差异、先修识别、清晰度；
- 按用例 rubric 权重折算为 0–100；
- 解析失败重试 1 次（追加“只输出 JSON”提示），仍失败 → `judge_failed`，不产出任何分数；
- 无密钥 → `blocked`；空回答 → `skipped`；正文超过 4000 字截断并标注。

文件：`backend/evaluation/judge.py`。

---

## 5. 真实 Harness

执行路径与线上一致：`create_task_and_message → run_task`（LangGraph + 真实工具权限 + 真实 Checkpointer/Store），不是 Prompt 单测。

- `--mode mock`：脚本化模型只输出决策 JSON，内容显式标注 mock；judge 强制 `skipped`。
- `--mode real`：真实 DeepSeek；每条用例单独执行。
- 课堂场景缺真实 PPT、设计场景未接入 → 落库为 `blocked` 并写明原因，不生成假分。
- 连续学习用例只重放学生历史提问，不伪造历史 Agent 回答。
- `context.setup.experience` 会在运行前写入经验夹具（active / candidate / deprecated），运行结束立即删除，用于验证经验门槛。
- 工具轨迹取真实 `task_events`（`tool_completed / tool_failed`），延迟取 `started_at → finished_at`，token 取 `task_executions` 实际值。
- 每次运行创建一个真实版本快照，用例记录关联 `version_snapshot_id` 与 6 个组件哈希（prompts / models / planner / tools / experience / test_set）。

迁移 `f6a7b8c9d0e1` 为 `evaluation_records` 增加 13 列：`category`、`mode`、`actual_plan`、`actual_output`、`tool_trace`、`rule_scores`、`judge_scores`、`review_status`、`version_set`、`model_name`、`latency_ms`、`prompt_tokens`、`completion_tokens`，并增加 `(school_id, category, created_at)` 索引。

文件：`backend/evaluation/runner.py`、`store.py`、`backend/alembic/versions/f6a7b8c9d0e1_add_evaluation_case_fields.py`。

---

## 6. 真实全量运行结果（60 条）

运行命令（分 4 批执行，合并结果 `backend/data/r6_eval/s6_real_full.json`）：

```
python -m evaluation.runner --mode real --case-id ...
```

总计：

| 指标 | 数值 |
|---|---|
| 用例数 / 完成 / blocked | 60 / 60 / 0 |
| 独立模型评价 | 60 条全部 `scored`，0 条 `judge_failed` |
| 规则失败用例 | 42 条（占 70%） |
| 规则平均分 | 83.60 |
| 独立模型平均分 | 89.07 |
| 平均延迟 | 10.82s（最慢 PK-004 23.14s） |
| 平均 prompt / completion token | 41,096 / 1,496 |
| prompt / completion 总量（任务内） | 2,465,763 / 89,783 |
| 工具调用总数 / 平均 | 106 / 1.77 |
| 任务内模型调用总数 | 215 |
| 停止原因 | finish 59、budget_wrap_up 1 |
| 实际发言 Agent 次数 | alex 40、mia 54、ethan 11 |

分类得分（独立模型分）：

| 类别 | 用例数 | 通过 | 失败 | judge 均分 | rule 均分 | 平均延迟 |
|---|---:|---:|---:|---:|---:|---:|
| 课程知识教学 | 15 | 7 | 8 | 94.40 | 87.33 | 9.75s |
| 动态教学策略 | 10 | 1 | 9 | 90.40 | 79.20 | 9.92s |
| 教学材料生成 | 8 | 4 | 4 | 90.88 | 87.38 | 8.07s |
| 先修知识与知识关联 | 10 | 0 | 10 | 81.80 | 78.70 | 11.16s |
| 个性化教学与错误诊断 | 7 | 3 | 4 | 83.00 | 83.71 | 12.48s |
| 多 Agent 协作与连续学习 | 6 | 0 | 6 | 83.83 | 80.83 | 17.14s |
| Agent 成长与回归 | 4 | 3 | 1 | 98.75 | 89.25 | 9.38s |

规则失败分布（62 条记录口径，含 2 条真实冒烟重复）：`answer_points` 37、`knowledge_points` 25、`plan_consistency` 13、`expected_agents` 3、`code_formula_format` 2。
按标签口径（60 条）：`knowledge_error` 39、`planning_error` 12、`agent_selection_error` 3、`format_error` 2。

独立模型 7 维平均分：

| 维度 | 平均分（0–5） |
|---|---:|
| 知识准确性 | 4.65 |
| 教学价值 | 4.53 |
| 教学方式适配 | 4.23 |
| 逻辑完整性 | 4.37 |
| Agent 角色差异 | 4.06 |
| 先修知识识别 | 3.48 |
| 解释清晰程度 | 4.50 |

---

## 7. 真实问题证据

### 7.1 规则与模型评分分歧（规则偏严，不是模型答得差）

KT-002（极限 ε-δ 直观解释）规则仅 `answer_points` 失败，judge 100 分。实际回答写了“任意小的误差容忍 ε>0”“你必须交出一个 δ>0”，但期望要点写的是“任意小的 ε”“存在 δ”，字面不连续导致未命中。

结论：`answer_points` / `knowledge_points` 是保守的字面覆盖检查，会漏判同义表达；不能单独用来判定教学失败，需与独立模型分并列展示（报告已分别给出 rule / judge 均值与依据）。

### 7.2 先修识别是最弱维度（3.48/5）

PK-008（Python 对商务数据分析的作用）judge 55 分，指出：

- 回答声称“培养方案原件第 13–14 页列出先修课程”，计划中先修诊断为 `insufficient_evidence`，存在编造页码嫌疑；
- 期望先修“Python 程序设计基础 B”未被提及；
- 期望要点 `pandas`、`自动化分析` 未出现；
- 计划只派了 Mia，期望含 Alex，角色差异不足。

该条已标记为需要人工抽检的高风险样本；在人工确认前，不据此修改课程数据或经验。

### 7.3 Planner 分类错误在真实运行中复现

`planning_error` 12 条，与 S1 的静态预判一致：

- 课程名“商务数据分析”含“数据分析”，PK-002 / PK-003 / PK-008 被误判为 `data_analysis`；
- “回归系数”“回归测试”触发 `data_analysis`（KT-009、GR-004）；
- “企业是否应该涨价/降价”先命中案例关键词，未进入论证（DS-008、CO-001）；
- “消费者剩余”因“消费者”被判 `case_analysis`（KT-006）；
- “面积”触发图形分析（KT-004）。

### 7.4 预算与长任务

PK-004 触发 `budget_wrap_up`：4 轮、7 次模型调用、79,264 prompt tokens、22.7s。说明跨课程迁移类问题仍可能逼近预算上限。

### 7.5 工具使用

60 条任务共 106 次工具调用（平均 1.77 次）；按 62 条落库记录统计，`tool_results` 无调用跳过 13 条，其余约 47 条发生过工具调用。没有出现工具执行失败导致的任务失败。

---

## 8. 测试分层与执行状态

| 层级 | 是否真实运行 | 说明 |
|---|---|---|
| 确定性规则测试 | 是 | 80 条评价相关单测（S1–S5），不依赖模型 |
| Mock 模型测试 | 是 | S4 在真实 PostgreSQL 跑通 KT-001（rule 94，judge 按设计跳过） |
| 真实模型集成测试 | 是 | 60 条用例全部真实 DeepSeek 执行并评分 |
| 端到端测试 | 是 | 真实任务链路 + 真实工具 + 真实 Checkpointer + 落库 |

本轮无法运行或未覆盖的部分：

- 课堂场景（真实 PPT 页快照）：无真实课件数据，Harness 标记 `blocked` 的能力已实现，但本批 60 条均为讨论场景，未触发；
- 设计场景：Harness 未接入，已在代码中显式 `blocked`；
- 人工抽检：尚未执行，`review_status` 全部为 `pending`，高风险样本已列出待复核；
- 引用页码规则：无课件场景，恒为 `skipped`，不计分。

测试结果：`tests/test_eval_*.py` 与 `test_evaluation_service / test_teaching_planner_rules / test_memory_layers` 合计 **229 passed**。

---

## 9. 数据清理

真实运行产生的临时数据已清理并复查：

| 对象 | 删除 | 复查剩余 |
|---|---:|---:|
| evaluation_records | 62 | 0 |
| capability_version_snapshots | 5 | 0 |
| conversations（R6EVAL-） | 0（逐条已删） | 0 |
| agent_experiences（运行写入） | 108 | 0 |

保留的成果文件：`backend/data/r6_eval/s6_real_full.json`、`s6_stats.json`、分批判结果与 `s4_mock_smoke.json`。

---

## 10. 未完成事项与风险

1. **用例规模仍为 60 条**，距离 400 条目标还有扩展空间；当前覆盖 7 类，但每类样本偏少，分类均分波动大。
2. **规则关键词匹配偏严**：`answer_points` / `knowledge_points` 的同义表达漏判已被真实样本证实，需要引入同义词表或改为语义匹配，但要避免把规则变成第二个模型评分。
3. **Planner 分类规则待修**：课程名包含“数据分析”导致先修类问题整体误判，这是本轮最明确的实现缺陷。
4. **无历史同基准版本**：版本对比工具已实现并通过单测，但本轮只能产出基线报告（`verdict=single_run`），不能声称“比上一版变强”；下一轮需保存并复用基线 summary。
5. **独立评分成本未计入任务预算**：judge token 在评分结果中单独记录，未进入 `task_executions` 预算，与第五轮工具内模型 token 的问题同类。
6. **人工抽检未执行**：PK-008 的页码真实性、先修结论正确性必须人工确认。

---

## 11. 结论

第六轮交付的是可运行、可复现、能区分失败的评测系统，而不是一份“看起来很好”的分数：

- 60 条用例全部真实执行，0 条 blocked，0 条评分失败；
- 独立模型均分 89.07，但规则判定 42 条存在失败项，两类结果并列呈现并解释了分歧原因；
- 真实运行暴露了 Planner 分类缺陷、先修识别薄弱（3.48/5）与预算压力，这些都能在代码、日志与落库记录中复核；
- 回归判定与成本对比工具已就位，但本轮没有历史基线，只能建立基线，不能宣称“变强”。

下一步应优先修复 Planner 分类规则与 `answer_points` 判定方式，再用同一命令复跑并生成真正的 old/new 对比。

---

## 12. 修复与验证（第六轮收尾）

### 12.1 修复内容

| 问题 | 修复 | 位置 |
|---|---|---|
| 课程名“商务数据分析”被当成“数据分析”关键词 | 匹配前先剔除课程名，只对剩余问题文本做关键词判断 | [teaching_planner.py](../../multi-agent-classroom/backend/app/services/teaching_planner.py) |
| “企业”“消费者”“面积”“曲线”“回归”等主题词误触发分类 | 图形词只保留图形操作与斜率；回归词拆为“回归结果/回归系数/回归分析”等；案例词去掉“企业/消费者” | 同上 |
| 概念题被判成数据分析或案例 | 概念/辨析判断提前到数据分析与案例之前；数据分析只在其后 | 同上 |
| 正确分类但策略不匹配 | 分类顺序调整后，PPT、推导、计算、复习、诊断等动作规则仍保持最高优先级 | 同上 |
| `answer_points` 同义表达漏判（KT-002） | 长要点（≥5 字）允许 75% 二元组命中；短要点仍要求完整出现，防止假通过 | [rules.py](../../multi-agent-classroom/backend/evaluation/rules.py) |
| 独立评分 token 未单独记账 | `evaluation_records.metrics` 新增 `judge_prompt_tokens` / `judge_completion_tokens`，与任务预算分开统计 | [store.py](../../multi-agent-classroom/backend/evaluation/store.py) |
| 成长类用例缺少经验夹具 | Harness 支持 `context.setup.experience`，运行前写入、运行后立即删除 | [runner.py](../../multi-agent-classroom/backend/evaluation/runner.py) |

### 12.2 验证结果

- 60 条用例分类一致性：修复前 **10 条不一致** → 修复后 **0 条不一致**。
- 新增 [test_planner_classification.py](../../multi-agent-classroom/backend/tests/test_planner_classification.py) 20 条参数化回归，覆盖课程名剔除、概念/案例/论证/数据分析/图形/迁移/复习/计算/代码等真实暴露过的误判。
- 规则新增 2 条测试：长要点同义容忍命中、短要点保持严格。
- 全量回归：**593 passed / 1 skipped / 2 failed**。2 条失败均在 `tests/test_skills_domain.py`，断言的是 Agent Skill 包范围与提示词内容；对应 personas / prompts 在更早轮次已修改，本次修复未触碰这些文件，属于既有失败，未在本轮掩盖或删除。

### 12.3 真实重跑（受影响 13 条，真实 DeepSeek + 真实库）

用例：12 条原 `planning_error` + KT-002（规则同义漏判代表）。

| 指标 | 修复前 | 修复后 |
|---|---:|---:|
| `planning_error` 用例 | 12 | 2 |
| 通过用例 | 0 | 4（KT-002、KT-006、KT-009、PK-002） |
| 新增失败用例 | - | 0 |
| 规则平均分 | 75.23 | 82.46（+7.23） |
| 独立模型平均分 | 83.31 | 84.00（+0.69） |
| 平均延迟 | 9.53s | 13.88s（+45.6%） |
| 平均 prompt token | 36,776 | 40,954（+11.4%） |

剩余 2 条 `planning_error`：

- PD-001：计划含 mia，但实际只有 alex 发言，`expected_agents` 与 `plan_consistency` 同时失败；
- PD-006：期望 alex+mia，实际 alex+ethan，计划也未包含 mia。

这两条属于 **Agent 实际参与与计划/期望不一致**，不是分类错误；计划已正确，问题在调度与发言覆盖，保留为真实失败。

### 12.4 必须如实说明的两点

1. 严格回归规则仍判本次对比为 `regression`：先修类 3 条样本的独立模型分从 69.67 降到 62.00（PK-002 71→60、PK-003 83→63、PK-008 55→63），触发“类别下降超过 5 分”。没有新增失败用例，总分上升 0.69；这与课程知识数据不足、3 条样本波动有关，不能据此宣称修复导致退化，也不能忽略。
2. 规则同义匹配仍未解决所有漏判：KT-004、KT-014 的 `answer_points` 仍为 0，独立模型分别给 100 分。说明二元组容忍只能缓解字面差异，不能替代语义判定；这类分歧继续保留为人工抽检对象。

修复验证产生的 13 条评估记录、1 个版本快照、14 条 Agent 经验已清理，复查剩余 0。
