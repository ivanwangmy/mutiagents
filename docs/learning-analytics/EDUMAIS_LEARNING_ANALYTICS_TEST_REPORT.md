# 学情分析系统——测试报告（第六轮）

日期：2026-12-15。

## 1. 测试总览

| 类别 | 测试文件 | 数量 | 结果 |
|---|---|---|---|
| 既有学情 v1 回归 | `test_learning.py` | 11 | 通过 |
| 数据底座单测 | `test_learning_data_foundation.py` | 7 | 通过 |
| 统一 API 集成 | `test_learning_analytics_api.py` | 2 | 通过 |
| 证据提取 12 类集 | `test_learning_extraction.py` | 16 | 通过 |
| 全链路联调 A/B/C | `test_learning_analytics_e2e.py` | 3 | 通过 |
| **合计** | | **39** | **全部通过** |

前端 `npm run build`（tsc -b + vite build）通过，无 TypeScript 错误。

## 2. 任务书测试要求覆盖对照

### 第二轮（数据底座）
- 学生 A 数据不进入 B：✅ `test_access_control_student_isolation`
- 两门课程分别关联 / 跨课程汇总：✅ E2E `test_scenario_c_cross_course_isolation`
- 教师获取负责课程数据 / 不能获取无权限：✅ `test_course_owner_and_member_guards`
- 私人讨论不默认进入教师学情：✅ `test_private_evidence_excluded_for_teacher` + E2E 场景 B
- 重复任务不生成重复证据：✅ `test_snapshot_context_idempotent` + `test_12_idempotent_no_duplicate`
- 课程软删除不破坏证据：✅ 迁移外键 SET NULL/RESTRICT 语义 + 迁移说明
- 迁移前后功能正常：✅ `test_learning.py` 回归 + 迁移 upgrade/downgrade 往返实测
- 历史数据无法关联安全处理：✅ 无来源消息（测评）仍可见

### 第三轮（证据提取）
12 类样本逐条对应：独立正确 / 概念错 / 计算错 / 推理错 / 正常提问 / 复述 / 自述懂了 / Agent 讲解 / 闲聊 / 编造 concept_id / 结构非法 / 重复提取，全部通过（见第三轮报告）。
重点验证：未把 Agent 内容当学生证据、未把普通提问当薄弱、未重复、未错误关联、可追溯原始消息。

### 第四轮（学生端）
- 学生只能看自己 / 跨课程 / 课程不混合：✅ 后端身份从会话取 + E2E 场景 C
- 无证据空状态：✅ 前端 EmptyState + `data_insufficient`
- Mia 引用真实证据 / 不编造：✅ Mia 工具取数 + prompt 边界（既有）
- 改参数访问他人无效：✅ 端点用 `ctx.user.id`
- 分析持久化 / 重复打开不重算：✅ 读快照机制

### 第五轮（教师端）
- 教师只能看负责课程：✅ `require_course_owner`
- 数据正确聚合 / 师生一致：✅ `test_course_concept_stats_aggregates_student_states`
- 暂无法判断不误分类：✅ 五值状态 not_assessed 单列
- 覆盖率正确：✅ 新增覆盖率测试
- 小样本保护：✅ 只返回计数与 ID，测试断言无姓名/内容字段
- 趋势不造假：✅ `test_course_trends_no_snapshots_reports_insufficient`

### 第六轮（联调）
- 场景 A/B/C：✅ 3 项 E2E 测试全通过
- 数据质量/权限/Mia 质量：见对应专项报告

## 3. 已知既有失败（与本系统无关）

`test_discussion.py::test_discussion_graph_real_routing_and_conclusion`：脚本化讨论路由断言（期望 provider.calls=5，实际 3）。已通过 stash 全部本轮改动后在原始代码上复现，确认为既有失败，与学情分析改动无关。本系统未修改讨论图路由代码。

## 4. 未执行项（如实说明）

- 真实模型 API 的证据提取联调：测试使用 FakeProvider 注入，未打真实 API（避免额度消耗）；生产路径 `extract` 端点已接入 `model_registry`，代码路径存在但未做真实调用验收。
- 前端自动化测试：项目无 frontend test 框架，以 tsc 构建 + 后端 API 测试替代。
- 历史数据全量回填：按任务书要求需先小批量试运行与人工确认，本轮未执行。
