# EduMAIS 学习数据底座报告（第二轮）

日期：2026-12-15。性质：第二轮交付报告。
前置：第一轮 5 份文档；迁移说明 `MIGRATION_NOTES_ROUND2.md`。

## 1. 本轮完成内容

基于现有 learning v1（不推倒重建），建成统一学习数据底座：

- 数据库迁移 `b1c2d4e5f6a7`：新增 5 张表、扩展 3 张表的可空字段。
- ORM 模型：`app/models/learning_analytics.py`（5 个新模型）+ 现有模型字段扩展 + 注册。
- 统一数据访问服务：`app/services/learning_data_service.py`，师生共用，全部经权限校验。
- 统一数据 API：`app/api/routes/learning_analytics.py`（7 个端点）并注册。
- 隐私缺口修复：`conversations.visibility` + 会话读取端点守卫 + 创建时推断可见性。
- 测试：5 个底座单测 + 2 个 API 集成测试。

## 2. 任务书规定的逐项交付回答

1. **新增了哪些表**：`message_learning_context`、`evidence_concept_links`、`student_concept_states`、`analytics_snapshots`、`learning_recommendations`（共 5 张）。
2. **修改了哪些表**：`conversations`（+visibility 及索引）、`learning_events`（+slide_index/source_kind）、`knowledge_evidence`（+7 个可空字段，含 source_message_id FK）。
3. **新增了哪些关联**：消息↔归属（伴随表）、证据↔知识点（多对多）、学生状态↔证据（state_reason+evidence 引用）、分析结果↔版本（snapshot 版本字段）、证据↔原始消息（source_message_id）。
4. **迁移是否成功**：成功。DB 实测 HEAD 从 `a7b8c9d0e1f2` → `b1c2d4e5f6a7`；5 张新表与 7 个字段均通过 `information_schema` 核验；ORM 元数据与 DB 列逐一比对 MATCH。
5. **测试是否通过**：新增 7 项测试全部通过（5 单测 + 2 集成）；回归 `test_learning.py` 通过。合计本轮验证 18 passed。
   - 已说明：`test_discussion.py::test_discussion_graph_real_routing_and_conclusion` 存在 1 项**既有失败**（脚本化路由断言 3≠5），已通过 stash 全部改动后在原始代码上复现，确认与本轮无关。
6. **是否存在待处理历史数据**：历史会话的 visibility 为 NULL，按旧行为处理，不回填（规则待人工确认）；历史证据新增字段为 NULL，视为旧版证据，不猜测、不覆盖。
7. **是否具备进入第三轮的条件**：具备。底座表、服务、API、权限、隐私隔离均已就位并通过测试。

## 3. 隐私缺口修复说明（最高优先级）

- 根因：`purpose="chat"` 自由讨论过去只挡 design，任何持 ID 者可读取。
- 修复：
  - `conversations.visibility`（private/course/classroom），创建时按 `_infer_visibility` 推断（design/无课程 → private；课堂 → classroom；课程 → course）。
  - 8 个会话读取/写入端点加 `_guard_visibility`：private 仅创建者可见（教师不自动获得访问权）。
  - `list_conversations` 过滤 private/design 会话（除本人）。
  - 教师学情聚合 `_visible_evidence_ids` 排除 `visibility='private'` 来源证据，无来源消息（测评）保留。
- 历史 NULL 保持旧行为，避免破坏既有数据；新数据受保护。

## 4. 数据一致性保障

- 师生共用 `learning_data_service` 与 `learning_evidence_service` 的 verdict 口径；教师视图只是"过滤私聊 + 聚合"，不另算一套分数。
- 证据唯一约束 `uq(source_table, source_id, knowledge_point_id)` 保证重复任务不重复记录（底座层继续沿用）。
- 状态表以 `(student, course, point)` 唯一，更新走 upsert，不改历史证据。

## 5. 已知限制与后续轮次处理

- 本轮只建底座，未做 Mia 证据提取与状态计算的实际填充（第三轮）。
- 完整 system prompt 未落库；如追求"决策可追溯"以 snapshot 的版本字段满足，全量 prompt 覆盖留待第六轮评估。
- 历史 visibility 回填规则需人工确认（报告建议：教师发起课程讨论=course，学生发起课程讨论=private）。
- 异步任务仍用进程内 asyncio，无持久队列；第三轮按任务书评估后再决定。

## 6. 文件清单

- 迁移：`backend/alembic/versions/b1c2d3e4f5a6_add_learning_analytics_foundation.py`
- 模型：`backend/app/models/learning_analytics.py`、`conversation.py`、`learning.py`、`teaching.py`、`__init__.py`
- 服务：`backend/app/services/learning_data_service.py`
- API：`backend/app/api/routes/learning_analytics.py`、`router.py`、`conversations.py`、`teacher.py`、`classroom_service.py`
- 测试：`backend/tests/test_learning_data_foundation.py`、`test_learning_analytics_api.py`
- 文档：本目录 `MIGRATION_NOTES_ROUND2.md`
