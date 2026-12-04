# 第三轮实施报告：课程知识体系与教学上下文

> 阶段状态：**已实现，真实 PostgreSQL 验证通过，待验收**。本轮只做课程知识基础设施与教学上下文装配，不进入教学 Planner（第四轮）。
>
> 环境说明：Docker 已恢复，PostgreSQL 16 / Redis 均 healthy。迁移已在真实库执行，
> 系统内已上传的《经济学（智能商务）2024 版本科培养方案》已真实导入专业知识中心。
> 未调用真实 DeepSeek API；完整测试套件未运行（用户要求分阶段验收）。

## 1. 本轮目标与边界

- 建立可追溯的课程画像、知识关系、学生掌握证据与教学上下文；
- 扩展已有模型，不新建 School / Major / Course 等重叠实体；
- 未审核关系、缺失画像、无证据学情必须如实标记，禁止模型补全；
- 不新增 Agent，不接入新的多 Agent 协作机制（留到第四轮 Planner）。

## 2. 数据模型与迁移

新增 `backend/app/models/teaching.py`：

| 表 | 作用 |
| --- | --- |
| `course_profiles` | 每门培养方案课程一份画像，9 维完整性，draft/approved |
| `knowledge_evidence` | 由学习事件/测评结果确定性派生的知识掌握证据，带来源表、来源行、置信度 |
| `learner_preferences` | 学生显式教学偏好，未设置时为 auto |
| `teaching_experiences` | 已验证教学经验（第五轮写入，本轮只读 validated） |

扩展现有模型：

- `knowledge_points`：`difficulty` / `importance` / `cognitive_level`（允许为空，不推断）；
- `knowledge_links`：`confidence` / `scope` / `version`；
- `curriculum_prerequisites`：`status` / `confidence` / `evidence` / `reviewed_by` / `reviewed_at`；
- `task_executions`：`teaching_context` / `teaching_plan` 快照。

迁移 [f3a1c9d2e8b4_add_teaching_knowledge_infrastructure.py](file:///d:/eduagents/multi-agent-classroom/backend/alembic/versions/f3a1c9d2e8b4_add_teaching_knowledge_infrastructure.py)

### 2.1 真实 PostgreSQL 验证（2026-12-04）

- 备份：`backend/data/backups/ai_classroom_before_r3_import.dump`（custom 格式，11.6 MB，TOC 399）。
- 迁移前版本：`c9d0e1f2a3b4`；迁移后：`f3a1c9d2e8b4`。
- 真实库原有 43 条课程级先修关系，迁移后全部为 `approved, confidence=0.6`。
- 4 张新表已创建；`knowledge_points` 迁移前为 0 条，回填 SQL 无可回填数据。
- 真实培养方案：`经济学（智能商务）2024 版本科培养方案`（published，73 门课程全部 confirmed）。
- 真实导入结果：
  - 知识源 1 个，章节 75 个（2 个培养目标/毕业要求 + 73 门课程）；
  - 知识点 73 个，全部 approved；
  - 先修知识关系 43 条，全部 approved、scope=course、平均置信度 0.60；
  - 课程画像 73 份，全部 draft、完整度均为 0.222（仅推导出课程类型/实践程度）；
  - 73 个知识点中 1 个绑定到真实开课（当前库仅有 1 门开课“商务数据分析”），其余保留 `curriculum_course_id` 等待开课。
- 真实数据检索验证：
  - `search_knowledge("商务数据分析")` 命中真实知识点；
  - 课程画像：`course_type=theory_practice`、`practice_level=none`、完整度 0.222；
  - 图谱查询返回 2 条已审核先修关系，未编造关系。

### 2.2 SQLite 迁移验证（构造旧版 schema + 历史行）

- 版本升级到 `f3a1c9d2e8b4`，4 张新表创建成功；
- 旧 `curriculum_prerequisites` 行回填为 `status=approved, confidence=0.6`；
- `knowledge_points.course_id` 成功回填到对应开课课程（`point.course_id == course.id`）；
- 旧版 `curriculum_prerequisites` 因 SQLite 不支持删除外键列，迁移使用 `batch_alter_table` 重建。

## 3. 服务实现

| 服务 | 关键行为 |
| --- | --- |
| [course_profile_service.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/course_profile_service.py) | 只从课程类别/学时确定性推导 `course_type`、`practice_level`；目标/重点/难点/评价方式为空；完整性=已填 9 维比例；空画像禁止 approved |
| [knowledge_graph_service.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/knowledge_graph_service.py) | 先修/后续/相关查询；默认只返回 approved 关系与 approved 知识点；未审核关系放 `candidates`；课程级先修状态过滤；学生/教师可见性判断 |
| [learning_evidence_service.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/learning_evidence_service.py) | 从 `learning_events` / `assessment_results` 幂等派生证据；verdict：`no_evidence` / `contacted_only` / `mastery_evidence` / `struggling` / `insufficient_evidence`；重复错误置信度 0.95；学生自查、教师查本课学生、管理员按同校 |
| [teaching_context.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/teaching_context.py) | 课程→已发布培养方案→画像→知识点→已审核关系→PPT→当前学生证据→偏好→经验；先修知识点跨课程补充证据；按 Alex/Mia/Ethan 差异化渲染；`context_version` 便于去重/审计 |
| [preference_service.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/preference_service.py) | 显式偏好读写，课程偏好需有课程访问权 |

修复：[learning_service.py](file:///d:/eduagents/multi-agent-classroom/backend/app/services/learning_service.py)
知识点匹配新增 `curriculum_course_id` 兜底，培养方案导入的知识点不再无法标注提问。

## 4. 培养方案导入与任务接线

- 导入时知识点绑定实际开课课程（无开课则保留 `curriculum_course_id`）；
- 历史知识点按 `curriculum_course_id` 批量回填 `course_id`；
- 为每门课程创建 draft 画像（只含确定性字段）；
- 先修关系按审核状态写入 `KnowledgeLink`：approved → approved，candidate → candidate；
- 培养方案发布时，逐门确认后课程级先修统一转 approved（原件解析置信度 0.6，手工 0.9）；
- `task_service.run_task` 装配 `TeachingContext` 并写入 `task_executions.teaching_context`，装配失败记录真实异常但不阻塞回答。

## 5. 新增 API

| 方法 | 路径 | 权限 |
| --- | --- | --- |
| GET | `/api/course-profiles?curriculum_version_id=` | 登录；非管理员仅已发布版本 |
| GET | `/api/course-profiles/by-curriculum-course/{id}` | 登录；已发布版本/管理员 |
| PUT | `/api/course-profiles/by-curriculum-course/{id}` | 管理员或该课程授课教师 |
| GET | `/api/course-profiles/completeness?version_id=` | 管理员；返回完整/不完整/平均完整度 |
| GET | `/api/knowledge/points/{id}/graph` | 登录；学生不含 candidates |
| GET | `/api/knowledge/course-prerequisites/{id}` | 登录；`include_candidate` 仅教师/管理员 |
| GET | `/api/teaching/evidence` | 学生本人 / 本课教师 / 同校管理员，写访问审计 |
| GET/PUT | `/api/teaching/preferences` | 登录；课程偏好校验访问权 |

## 6. Mia 工具（真实后端数据）

- `course_profile_query`：课程画像 + 完整性 + 缺失字段；缺失/不完整明确提示，不编造。
- `knowledge_graph_query`：按知识点或自然语言查询已审核先修/后续/相关；未知返回 `unknown=true`。
- `learning_evidence_query`：学生只能查自己，教师只能查本人课程学生；返回 verdict/置信度/限制说明，并写 `learning_access_logs`。

三个工具已注册到工具注册表并加入 `mia.yaml` 的 `tool_permissions`。

## 7. 验收场景与测试证据

测试文件：[test_teaching_knowledge.py](file:///d:/eduagents/multi-agent-classroom/backend/tests/test_teaching_knowledge.py)

| # | 场景 | 断言结果 |
| --- | --- | --- |
| 1 | 已修读先修课程且有掌握证据 | `mastery_evidence`，correct_count=1 |
| 2 | 已修读但缺少掌握证据 | 仅有提问 → `contacted_only` |
| 3 | 未修读先修课程 | 无证据 → `no_evidence` |
| 4 | 知识点存在明确困难 | 两次错误 → `struggling`，incorrect_count=2 |
| 5 | 先修关系尚未审核 | 学生图谱/课程先修不返回 candidate；管理员 `include_candidate` 可见 |
| 6 | 多课程关联知识点 | 跨课程 related 返回 `cross_course=true` |
| 7 | 课程与培养方案版本不一致 | `warnings` 含 `version_mismatch`、`curriculum_not_published` |
| 8 | 学生无权读取其他学生学情 | API 403；Mia 工具 `forbidden_scope`；访问日志落库 |
| 9 | PPT 上下文缺失 | `ppt=None`、`ppt_page=None`，不伪造页码 |
| 10 | 课程画像不完整 | `completeness=0.222`、`limited_profile=true`、缺失字段列出 |

执行结果（SQLite）：

```text
tests/test_teaching_knowledge.py .......... 10 passed
tests/test_knowledge_center.py + test_tools.py + test_learning.py
  + test_curriculum_admin.py + test_business_models.py ........ 80 passed
tests/test_capability.py (修正陈旧断言后) ......... 9 passed
tests/test_agents.py + test_discussion.py + test_memory.py + test_experience.py
  + test_classroom_task_wiring.py + test_mia_knowledge.py 通过
```

## 8. 测试基线修正（非运行时行为变更）

以下断言来自更早轮次，已落后于当前 persona/工具配置，本轮一并校正并如实记录：

- `test_tools.py`：工具总数 20 → 23；Mia 实际工具集补齐 statistics / python_sandbox / 3 个新工具；技能集补齐 5 个数据技能。
- `test_capability.py`：移除“statistics 不能出现在 Mia”的旧断言，改为验证 Mia 独有 3 个教学工具与 `learning_analytics_query` 分化。
- `test_mia_knowledge.py`：`data_cleaning` 已进入 Mia 商务数据分析技能范围，断言改为存在；保留 `machine_learning_analysis` 不在提示词中的边界。
- `test_knowledge_center.py`：种子先修关系显式写 `status=approved`，对应新的审核字段。

## 9. 已知限制 / 待后续轮次

1. **完整测试套件未运行**：用户要求分阶段验收，`pytest tests --ignore=tests/test_teacher_workspace.py` 被中止，未记为通过。
2. `tests/test_teacher_workspace.py` 仍有 BOM 收集阻塞（历史问题）；本轮 git diff 仅显示 BOM 数量变化，无逻辑修改。
3. 真实库仅有 1 门开课，因此 73 个知识点中只有 1 个能绑定 `course_id`；其余在开课后或通过回填脚本绑定。
4. 未调用真实 DeepSeek API，未验证模型对 `render_for_agent` 的实际遵循度（第四轮 Planner 一并验收）。
5. 前端未改动：课程画像维护、证据展示与偏好设置仅提供 API。
6. 教学 Planner、动态发言顺序、质量检查与整合尚未开始（第四轮）。
7. 真实库已备份；如需回滚：`docker exec -i ai-classroom-postgres pg_restore -U classroom -d ai_classroom --clean --if-exists < backup.dump`（执行前先停写）。

## 10. 本轮交付清单

新增：

- `backend/app/models/teaching.py`
- `backend/app/services/{course_profile_service,knowledge_graph_service,learning_evidence_service,teaching_context,preference_service}.py`
- `backend/app/api/routes/teaching.py`
- `backend/app/schemas/teaching.py`
- `backend/app/tools/builtin/{course_profile_query,knowledge_graph_query,learning_evidence_query}.py`
- `backend/alembic/versions/f3a1c9d2e8b4_add_teaching_knowledge_infrastructure.py`
- `backend/tests/test_teaching_knowledge.py`

修改：

- `backend/app/models/{knowledge,curriculum,task,__init__}.py`
- `backend/app/services/{knowledge_service,curriculum_service,learning_service,task_service}.py`
- `backend/app/schemas/knowledge.py`
- `backend/app/api/router.py`
- `backend/app/tools/registry.py`
- `backend/app/agents/personas/mia.yaml`
- 陈旧测试断言 4 个文件（见第 8 节）
