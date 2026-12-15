# 教师端课程整体学情分析报告（第五轮）

日期：2026-12-15。性质：第五轮交付报告。

## 1. 完成内容

基于与学生端完全相同的统一数据底座（无独立教师库），完成教师端课程整体学情。

前端（升级 `CourseInsightsPage` / `LearningInsightsPanel` 的 owner 视图）：
- **数据覆盖率**：课程成员数、有足够证据可分析人数、覆盖率；明确"未产生足够证据的学生不计入掌握/不掌握比例，也不被判为困难"。
- **知识点掌握分布表**：每知识点按五值状态（掌握较好/正在形成/初步接触/需要支持/暂无法判断）统计人数 + 证据数，来自 `analyticsCourseConceptStats`（真实 `student_concept_states` 聚合）。
- **共性困难/薄弱点**：「常见错误」「薄弱知识点（仅客观测评）」来自真实测评 detail；私聊来源由后端 `_visible_evidence_ids` 排除。
- **Mia 教学建议入口**：「和 Mia 讨论课程学情」以「课程学情分析」预设创建 Mia 会话；Mia 经工具读取真实数据回答。
- **趋势**：`analyticsCourseTrends` 读真实快照，无历史则标记数据不足。
- 保留既有测评录入、客观分布、学生反馈等功能。

后端：
- 复用第二/三轮的 `get_course_concept_stats`、`get_course_all_students_evidence`、`get_learning_trends`，均经 `require_course_owner` 权限校验。
- 教师聚合只纳入 `visibility IN (course, classroom)` 或无来源消息（测评）的证据；private 讨论不入库教师视图。

## 2. 任务书重点验收项

- 教师只能访问负责课程：`require_course_owner` 校验 `course.teacher_id`，改 `course_id` 无效。✅
- 所有学生数据正确聚合：`get_course_concept_stats` 按 point 聚合五值状态人数。✅
- 学生个人状态与课程整体统计一致：师生共用 `student_concept_states` 与相同五值定义；新增测试验证学生 A 的 developing 状态出现在课程统计中。✅
- 暂无法判断学生不被误分类：单独列 `not_assessed`，不计入比例。✅
- 覆盖率计算正确：有足够证据人数 / 课程成员数；新增测试验证。✅
- 私人自由讨论不泄露：`_visible_evidence_ids` 排除 private 来源。✅
- 小样本不暴露可识别信息：教师端只返回计数与知识点 ID，不含姓名/私人内容；测试断言无 `student_names/content` 字段。✅
- 趋势基于真实快照、无历史不造假：`get_learning_trends` 返回 `data_insufficient`；新增测试验证。✅
- 分析结果可保存并追溯：快照挂 evidence_ids/版本/生成时间。✅

## 3. 测试与验证

- 新增 2 项后端测试（师生一致性聚合、趋势数据不足），`test_learning_data_foundation.py` 共 7 项通过。
- 前端 `npm run build`（tsc + vite）通过。
- 教师学情 API 需登录 + owner 权限（第二轮鉴权测试覆盖）。

## 4. 已知限制

- 群体分布采用表格/数字卡片，无图表库（沿用项目现状，符合"不为视觉效果堆砌图表"要求）。
- 共性困难的详细文字分析由 Mia 会话基于真实数据生成，不硬编码在页面。
- 个体学生报告未开放（任务书要求独立授权机制，本轮不擅自开放）。

## 5. 进入第六轮条件

具备：教师端课程整体学情页、知识点分布、共性困难、覆盖率、趋势、Mia 教学建议入口、权限与匿名化、师生同源一致性测试全部就位。
