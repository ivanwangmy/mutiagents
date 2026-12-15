# Mia 学习证据提取与状态更新报告（第三轮）

日期：2026-12-15。性质：第三轮交付报告。

## 1. 完成内容

按任务书第三轮，实现"原始交互 → 证据提取任务 → Mia 分析 → 结构化校验 → learning_evidence → 状态更新"完整链路，**证据提取与状态更新分离**，模型不直接改掌握度。

新增代码（均在 `backend/app/learning_extraction/`）：
- `prompt.py`：证据提取系统 Prompt（三类信号分开、来源 4 分类、禁编造 ID、寒暄过滤）。
- `schema.py`：`EXTRACTION_JSON_SCHEMA` + `validate_extraction`（jsonschema 校验；candidate_id 不在候选集合内 → 降级 unmatched，拦截编造 ID）。
- `service.py`：`extract_and_store`（可注入 provider；结构性排除 Agent/system 内容；幂等 `(source_table, source_id, evidence_type)`；一证据多知识点写 `evidence_concept_links`；写 `evidence_layer/assistance_context/source_message_id/analysis_version`）。
- `state_rules.py`：`compute_state`（五值状态规则，含"一次错误不定薄弱""历史强掌握+一次错误→needs_observation 不直接退步"）。
- `state_updater.py`：`refresh_states_for_student_course`（证据汇总 → 规则 → `upsert_concept_state`）。
- `task_runner.py`：`ExtractionTaskRunner`（进程内 asyncio，重试、幂等、失败记录、状态查询）。
- API：`learning_extraction.py`（`/extract` 异步触发、`/tasks/{id}` 查询、`/states/refresh` 重算），已注册。

## 2. 证据提取规则落实

- 正向：独立正确解释/推导/应用、主动纠错 → `correct=True`，权重高。
- 负向：概念/推理/计算错误 → `correct=False`。
- 中性：正常提问、不确定、要求解释 → `correct=None`，`learning_signal=knowledge_question`，**不认定薄弱**。
- 来源归因：`independent` / `after_hint` / `paraphrased` / `agent_generated`（后者结构性排除）。
- 寒暄/闲聊：`has_learning_evidence=false`，跳过。
- ID 安全：student/course/message 由后端从真实事件提供；模型输出的 concept_id 必须在候选集合内，否则降级。

## 3. 状态更新机制落实

- 五状态：`not_assessed/emerging/developing/proficient/needs_support`。
- 判断因素：证据数量、质量、是否独立、正负向、时间、提示情况、是否有结果证据。
- 关键规则：
  - 无证据 → `not_assessed`（不因未参与判为不会）；
  - 一次错误 → `emerging`（不判 needs_support）；
  - 多次错误且无独立正确 → `needs_support`；
  - 多次独立正确 + 结果证据 → `proficient`；
  - 历史强独立掌握 + 最近一次错误 → `proficient` + `needs_observation`（不直接退步）。
- `state_reason` 保存判定依据；`analysis_version=state-v1` 可追溯。

## 4. 异步与数据质量

- 异步：`asyncio.create_task`，`_handles` 去重；重试默认 2 次；失败写 task.error；`get/list/cancel` 状态查询。
- 幂等：证据唯一键 `(source_table, source_id, evidence_type)` + 状态 `(student, course, point)` upsert。
- 失败记录：校验失败/输出格式错误返回 `status=failed` 并记录原因，不写库。
- 历史回填：提供批量入口设计（task_runner.submit 可循环调用）；**未经确认不执行全量历史回填**（任务书 §8）。

## 5. 测试结果

测试集：`tests/test_learning_extraction.py`（16 项，全部通过），逐条对应任务书 §9 的 12 类样本：

| # | 样本类型 | 验证点 | 结果 |
|---|---|---|---|
| 1 | 独立正确 | independent + correct=True | 通过 |
| 2 | 概念错误 | correct=False | 通过 |
| 3 | 计算错误 | learning_signal=calculation_error | 通过 |
| 4 | 推理错误 | 记录为负向 | 通过 |
| 5 | 正常提问 | correct=None，不认定薄弱 | 通过 |
| 6 | 复述 Agent | paraphrased + 低置信 | 通过 |
| 7 | 自述"懂了" | self_report 低强度 | 通过 |
| 8 | Agent 内容 | 结构性排除，skipped，模型未调用 | 通过 |
| 9 | 闲聊 | 无证据 skipped | 通过 |
| 10 | 编造 concept_id | 降级 unmatched | 通过 |
| 11 | 结构非法 | 校验异常 | 通过 |
| 12 | 重复提取 | 幂等命中，无重复 | 通过 |
| + | 状态规则 4 项 + 状态落库 1 项 | 一次错误/强掌握/反复错误/落库 | 通过 |

重点验证全部通过：未把 Agent 内容当学生证据、未把普通提问当薄弱、未重复记录、未错误关联、原始消息可追溯（source_message_id）、编造 ID 被拦截。

回归：`test_learning.py` + `test_learning_data_foundation.py` 共 16 项通过。

## 6. 已知限制

- 任务状态在进程内，进程重启后已完成态丢失（证据已落库，幂等保证不重复）；跨进程持久队列留待后续基础设施决策。
- 历史消息回填尚未执行（需先小批量试运行并人工确认，符合任务书 §8）。
- 证据提取当前由教师/系统 API 触发；与课堂实时交互的自动挂钩可在第四/五轮页面联调时接入。

## 7. 进入第四轮条件

具备：证据提取、结构化校验、知识点匹配、状态更新、异步任务、测试集全部就位并通过测试。
