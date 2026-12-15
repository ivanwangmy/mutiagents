# 学情分析系统——性能与成本报告（第六轮）

日期：2026-12-15。性质：基于代码与测试的分析，非生产压测。

## 1. 响应时间设计

- 学生打开学情页：优先读已有快照/状态表（单点查询，命中 `ix_scs_student`、`ix_snap_student` 索引），不重新分析全量历史。
- 教师打开课程学情：`get_course_concept_stats` 一次查询 `student_concept_states`（命中 `ix_scs_course_point`）+ `get_course_all_students_evidence` 按成员聚合。
- 无新证据不重复调模型；刷新按钮显式触发。
- 未做真实生产负载压测（测试用内存 SQLite 小数据集），大班型（如 200 人）聚合延迟未实测。

## 2. Token 成本控制

- 事实统计/计数由后端确定性计算，**不消耗模型 token**。
- 模型调用仅用于：证据提取（每条有效消息一次，temperature=0.1，max_tokens=800）与 Mia 对话解释。
- `learning_analytics_query`/`learning_evidence_query` 每任务调用上限 6 次（persona 配置）。
- 证据提取可注入 provider，测试不打真实 API（避免额度消耗）。
- 异步任务失败重试默认 2 次，指数退避短间隔（0.05s），不造成调用风暴。

## 3. 数据库查询效率

- 新表索引：`ix_mlc_student_course`、`ix_mlc_classroom`、`ix_ecl_point`、`ix_scs_course_point`、`ix_scs_student`、`ix_snap_scope_course_time`、`ix_snap_student`、`ix_rec_*`。
- 复用既有索引：`ix_le_student_course`、`ix_le_course_time`、`ix_knowledge_evidence_student/point`。
- 幂等唯一约束避免重复处理同一消息/证据。

## 4. 异步任务

- 进程内 asyncio，无持久队列；任务状态在内存字典，进程重启后已完成态丢失（证据已落库，幂等保证不重复）。
- 未做积压压力测试；大批量历史回填若一次性提交可能产生积压，建议分批。

## 5. 重复处理防护

- 证据：`uq(source_table, source_id, evidence_type)` + `extract_and_store` 幂等命中检查。
- 状态：`(student, course, point)` upsert，重算不新增行。
- 快照读优先，无新证据不重算。

## 6. 未决性能事项

- 大规模聚合（数百学生 × 数十知识点）未压测；如上线前发现慢查询，优先为 `student_concept_states(course_id, knowledge_point_id)` 与 `analytics_snapshots(scope, course_id, generated_at)` 补覆盖索引。
- 记忆依赖 `CHECKPOINTER_BACKEND=postgres`（已配置）；跨会话记忆读取有检索开销，未压测。
- Redis 当前仅做 SSE 广播，未用作数据缓存；如页面打开慢可引入快照缓存（本轮未引入，遵循"不无理由新增基础设施"）。
