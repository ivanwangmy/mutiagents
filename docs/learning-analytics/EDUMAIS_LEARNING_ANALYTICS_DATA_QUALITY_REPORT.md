# 学情分析系统——数据质量报告（第六轮）

日期：2026-12-15。

## 1. 数据真实性

- 所有学情页面数据来自真实事件与测评：学生/教师视图读 `learning_events`、`knowledge_evidence`、`student_concept_states`、`analytics_snapshots`，无 mock、无静态数字。
- 状态由规则从证据计算（`state-v1`），模型不直接写 mastery_level；Mia 只解释证据。
- 无证据时显示空状态或 `data_insufficient`，不生成虚构分数/趋势。

## 2. 归属与可追溯

| 检查项 | 机制 | 结论 |
|---|---|---|
| 学生归属 | 归属快照 `message_learning_context.student_id`（写入时解析） | 通过 |
| 课程归属 | 快照 course_id + `require_read_student` 成员校验 | 通过 |
| 原始消息可追溯 | `knowledge_evidence.source_message_id` + `source_table/source_id` | 通过 |
| 分析结果可追溯 | `analytics_snapshots` 挂 evidence_ids/concept_ids/覆盖率/生成时间/分析版本 | 通过 |

## 3. 证据质量

- 去重：`uq_knowledge_evidence_source`、`uq_message_learning_context_message`、`uq_student_concept_state`、`uq_evidence_concept`；任务重复执行不产生重复证据（测试验证）。
- 来源归因：independent/after_hint/paraphrased/agent_generated 四分类；Agent 内容结构性排除，复述低置信。
- 三类信号分开：客观测评 / 对话困难 / 学生自述分栏，不合并计分。
- 证据更新：新证据新增行 + 状态重算，历史证据不可变。
- 时间窗口：沿用 `learning_evidence_service` 的 180 天窗口；但历史强独立掌握证据不因一次近期错误直接判退步（规则显式处理）。

## 4. 偏差检查

| 潜在偏差 | 检查结果 |
|---|---|
| 行为当效果 | 提问记 `question_contact` 低置信、correct=None；参与次数不参与掌握计算 |
| 一次错误定薄弱 | 规则：单次负向 → emerging，非 needs_support（测试验证） |
| 一次正确定掌握 | 规则：需多次独立正确 + 结果证据才 proficient |
| Agent 答案当学生掌握 | Agent 发言不产生证据（结构性排除，测试验证） |
| 复述当掌握 | paraphrased 低置信 + assistance_context 标记 |
| 无证据当不会 | not_assessed，明确"不因未参与判为不会" |
| 相关性当因果 | Mia prompt 行为边界禁止（既有），跨课程关联表述为"可能性" |

## 5. 未决数据质量事项

- 历史会话 visibility 为 NULL（按旧行为），未回填；历史证据新增字段为 NULL（视为旧版证据）。
- 历史消息全量回填未执行（需人工确认范围与小批量试运行）。
- `knowledge_events.classroom_session_id` 字段历史上未写入，本轮底座提供伴随表可记录，但存量数据无法补全（不猜测）。
