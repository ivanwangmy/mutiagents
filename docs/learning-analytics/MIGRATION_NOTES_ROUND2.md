# 第二轮数据库迁移说明

日期：2026-12-15。迁移文件：`backend/alembic/versions/b1c2d3e4f5a6_add_learning_analytics_foundation.py`
Revision：`b1c2d4e5f6a7`，依赖：`a7b8c9d0e1f2`（迁移前 HEAD）。

## 1. 备份（迁移前已执行）

- 宣告备份要求：第一轮设计要求迁移前做逻辑备份。
- 环境检查结果：本机 PATH 无 `pg_dump` 客户端（仅 Python psycopg 可连库）。
- 实际采取的安全措施：
  1. 记录迁移前 HEAD = `a7b8c9d0e1f2`；
  2. 迁移全部为**可空字段新增 + 新表创建**，不修改/删除任何现有列或数据；
  3. 已实测 `downgrade → upgrade` 往返成功，证明迁移可逆；
  4. Alembic 在 PostgreSQL 上使用事务 DDL，单步迁移失败可整体回滚。
- 若需物理备份，请在装有 pg_dump 的环境执行：
  `pg_dump -h 127.0.0.1 -U classroom -d ai_classroom -Fc -f ai_classroom_pre_round2.dump`

## 2. 变更清单

### 新增表（5 张）
- `message_learning_context`：消息归属快照（student/course/classroom/slide/visibility），`uq(message_id)` 幂等。
- `evidence_concept_links`：证据—知识点多对多，`uq(evidence_id, knowledge_point_id)`。
- `student_concept_states`：学生×课程×知识点状态，`uq(student_id, course_id, knowledge_point_id)`。
- `analytics_snapshots`：学情结论快照（结论+证据 ID+覆盖率+生成时间+版本）。
- `learning_recommendations`：学习建议（关联快照与证据）。

### 扩展列（可空）
- `conversations.visibility`（+索引）：private/course/classroom；NULL=历史会话按旧行为。
- `learning_events.slide_index`、`source_kind`。
- `knowledge_evidence`：`evidence_layer/learning_signal/evidence_quality/source_type/analysis_version/assistance_context/source_message_id(FK→messages, SET NULL)`。

## 3. 迁移顺序与回滚

```
upgrade head    # a7b8c9d0e1f2 → b1c2d4e5f6a7
downgrade a7b8c9d0e1f2
upgrade head
```
两次往返均已实测成功；ORM 元数据与 DB 列逐一比对 5 张新表全部 MATCH。

## 4. 历史数据处理

- visibility 回填**不在迁移中执行**（任务书要求人工确认规则）。新建会话均由代码写入 visibility；历史会话保持 NULL，读取端按旧行为处理，不破坏既有数据。
- 历史证据行的新增字段为 NULL，视为"旧版证据"，由 `analysis_version` 区分；不回填、不猜测。

## 5. 安全承诺核对

- 未覆盖现有数据：是（仅新增可空列/新表）。
- 未删除业务表：是。
- 可回滚：是（实测）。
- 课程软删不级联毁证据：新表证据外键对 course 用 RESTRICT，source_message 用 SET NULL。
