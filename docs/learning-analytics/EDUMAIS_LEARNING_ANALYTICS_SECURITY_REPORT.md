# 学情分析系统——权限与安全报告（第六轮）

日期：2026-12-15。

## 1. 权限矩阵落实

| 主体 | 规则 | 实现 |
|---|---|---|
| 学生 | 仅本人学情/证据；跨课程仅有权课程 | 端点用 `ctx.user.id`，不信任前端参数；`get_student_all_courses_evidence` 按 memberships 过滤 |
| 教师 | 仅负责课程整体；默认不含私人讨论 | `require_course_owner` 校验 teacher_id；`_visible_evidence_ids` 排除 private |
| Mia | 只能经工具在后端权限内取数 | `learning_analytics_query`/`learning_evidence_query` 已授权且经后端校验+审计 |
| 管理员 | 仅访问审计与保留期清理 | `/admin/learning/*` + require_admin |

## 2. 隐私缺口修复（本轮最高优先级）

**问题**：`purpose="chat"` 自由讨论过去无服务端归属校验，持有 conversation_id 的任何用户（含教师）可读取。

**修复**：
- `conversations.visibility`（private/course/classroom）+ 8 个会话端点 `_guard_visibility`；private 仅创建者可访问。
- 创建时 `_infer_visibility` 推断：design/无课程 → private，课堂 → classroom，课程讨论 → course。
- `list_conversations` 过滤 private/design 会话（除本人）。
- 教师学情聚合排除 private 来源证据。
- 历史 NULL 保持旧行为（避免破坏既有数据），规则待人工回填确认。

## 3. 越权防护验证

- 学生改 student_id 参数：`ctx.user.id` 忽略参数，无效。
- 学生改 course_id：经成员资格校验，非在课课程被拒。
- 教师改 course_id：`require_course_owner` 拒绝非负责课程。
- 小样本保护：教师端只返回计数与知识点 ID，测试断言无姓名/私人内容字段。
- Agent 工具：Mia 身份解析失败返回 `_denied`；无通用 SQL 工具，不绕过后端。

## 4. Prompt 注入防护

- Mia system prompt 明确"不引用其他学生数据""越权明确拒绝""不编造历史"。
- 后端工具层独立校验，不依赖 prompt 自觉：注入使 Mia "想看"他人数据也无法通过 `access_allowed`。
- 无法在 prompt 层保证 100%，但数据泄露需同时突破后端权限，风险可控。

## 5. 审计

- 学情读取写 `learning_access_logs`（既有机制），管理员可查。
- 证据提取有 analysis_version；快照有 prompt_version/model_version，生成过程可追溯。

## 6. 未决安全事项

- 历史自由讨论 visibility 未回填，仍按旧行为（对持 ID 者可见）；**建议尽快确认回填规则并执行**，否则历史私聊仍可能暴露。
- 完整 prompt 未落库；如需"决策级可追溯"建议第六轮后单独评估。
- 教师端个体学生报告未开放（符合任务书）。
