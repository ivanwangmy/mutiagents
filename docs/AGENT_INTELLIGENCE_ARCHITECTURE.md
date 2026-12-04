# AGENT_INTELLIGENCE_ARCHITECTURE — EduMAIS Agent Intelligence 2.0 总体架构

> 版本：v2.0-design（第二轮）
> 输入：`docs/audit/*` 五份真实审计
> 约束：只有 Alex / Mia / Ethan 三个 Agent；不新建 Agent；复用现有 LangGraph、工具、Skill、事件与权限体系

---

## 1. 设计目标

把「多 Agent 对话系统」升级为「课程感知型多智能体教学系统」，落地六条主链：

1. 课程画像 → 2. 专业知识网络 → 3. 学生知识证据 → 4. 教学上下文 → 5. Teaching Planner → 6. 差异化 Agent 协作与质量检查。

不以新增 Agent 解决能力问题，而以「上下文 + 计划 + 工具 + 记忆」增强同一批 Agent。

---

## 2. 模块边界

| 层 | 模块 | 职责 | 不负责 |
|---|---|---|---|
| 知识层 | `course_profile_service` | 课程画像 CRUD 与完整性 | 不做教学决策 |
| 知识层 | `knowledge_graph_service` | 知识点/先修/关联查询 | 不生成解释 |
| 证据层 | `learning_evidence_service` | 从真实事件派生掌握证据 | 不打分、不推断「会/不会」 |
| 上下文层 | `teaching_context_service` | 最小必要上下文装配 + 权限过滤 | 不做 Agent 调度 |
| 决策层 | `teaching_planner` | 输出结构化 TeachingPlan | 不生成教学正文、不是 Agent |
| 执行层 | `DiscussionRunner`（改造） | 按计划调度、注入差异化上下文、最终整合 | 不修改课程事实 |
| 能力层 | `tools/builtin/course_knowledge.py` 等 | 提供可调用知识/证据/教学工具 | 不越权读取 |
| 记忆层 | `memory/*`、`teaching_experience_service` | 五层记忆与教学经验生命周期 | 不自动改 Prompt |
| 评价层 | `evaluation/*` | 测试集、规则评价、独立模型评价、归因、回归 | 不自动发布经验 |

---

## 3. 目标架构图

```
用户提问
  │
  ▼
API 权限校验（会话成员 / 课程角色 / 学情 scope）
  │
  ▼
TeachingContext 装配（最小必要 + 证据来源 + 时间戳）
  ├─ 课程与培养方案版本
  ├─ 当前章节 / 知识点 / 相关先修 / 相关后续
  ├─ 学生知识证据（仅本人；教师仅授权课程）
  ├─ PPT 当前页（课堂场景）
  ├─ 教学偏好（显式 > 自动）
  └─ 已验证教学经验（按课程/知识点过滤）
  │
  ▼
Teaching Planner（确定性规则 + 可选模型校正，输出 TeachingPlan）
  │
  ▼
DiscussionRunner（LangGraph）
  ├─ dispatch：按计划候选顺序选人（可跳过、可只派 1 人）
  ├─ agent_turn：注入「计划 + 本人相关上下文」
  ├─ 工具：知识/证据/教学工具（权限差异化）
  └─ finalize：质量检查 + 最终答案整合（必要时）
  │
  ▼
消息落库 + SSE + 学习证据记录 + 评测/经验候选
```

---

## 4. 关键决策

### 4.1 Planner 不是 Agent

- 无独立人格、无自由对话；
- 输出严格结构化的 `TeachingPlan`；
- 优先规则，模型只做「在候选中选择」或在规则无法分类时兜底，且必须可回退。

### 4.2 上下文按 Agent 裁剪，而不是「一份上下文给所有人」

- Alex：概念定义、知识点原文、先修链、推导所需事实；
- Mia：课程画像、知识点关系、学情证据、教学经验；
- Ethan：学生视角触发点、常见误区、反例素材；
- 所有 Agent 共享：当前问题、公开讨论转录、教学计划摘要。

### 4.3 不信任前端

- 学生身份、课程权限、学情数据一律由后端从会话与登录态解析；
- 前端只允许提交「教学偏好」这类低风险意图，且必须校验取值枚举。

### 4.4 事实与推断分离

- 知识事实必须带来源（培养方案/资料/知识点/页码）；
- 学情结论必须带证据类型、时间、置信度；
- 缺少证据时输出 `unknown/insufficient_evidence`，不得等价为「不会」。

---

## 5. 接口与数据结构总览

| 结构 | 位置（计划） | 关键字段 |
|---|---|---|
| `CourseProfile` | `models/teaching.py` | course_type, positioning, objectives, core_domains, key_points, difficult_points, teaching_methods, practice_level, assessment_methods, completeness |
| `KnowledgeEvidence` | `models/teaching.py` | student_id, course_id, knowledge_point_id, evidence_type, correct, score_ratio, confidence, source, occurred_at |
| `TeachingExperience` | `models/teaching.py` | course_id, knowledge_point_id, problem_pattern, cause, strategy, agents, validation_method, version, review_status |
| `LearnerPreference` | `models/teaching.py` | user_id, course_id, preferences(json) |
| `TeachingContext` | `services/teaching_context.py` | user, course, curriculum, chapter, points, prerequisites, evidence, ppt, preference, experiences |
| `TeachingPlan` | `services/teaching_planner.py` | problem_type, goal, depth, points, prerequisite_diagnosis, strategies, agents, tools, quality_checks, synthesis |
| `EvaluationRecord` | `models/teaching.py` | case_id, plan, output, tool_trace, scores, failure_labels, versions |

API 设计（REST，统一走现有鉴权与 CSRF）：

```
GET    /api/course-profiles?course_id=&curriculum_course_id=
PUT    /api/course-profiles/{curriculum_course_id}        # 管理员/授课教师
GET    /api/knowledge/graph/prerequisites?point_id=
GET    /api/knowledge/graph/prerequisites?curriculum_course_id=
GET    /api/learning/evidence?course_id=&knowledge_point_id=&student_id=
GET    /api/teaching/plan/preview?conversation_id=&question=   # 管理员/授课教师，只读
GET    /api/teaching/experiences?course_id=&knowledge_point_id=
PATCH  /api/teaching/experiences/{id}                     # 人工审核
```

---

## 6. 执行流程（一次真实提问）

1. `api/routes/conversations.py`：校验登录、会话成员、课程成员。
2. `task_service.run_task()`：读任务/会话/历史 → 构建课堂 PPT 上下文（已有）。
3. **新增** `build_teaching_context()`：解析课程、培养方案、知识点、先修、证据、偏好、经验；写入 `task_executions.teaching_context` 快照。
4. **新增** `TeachingPlanner.plan()`：输出 `TeachingPlan`；写入 `task_executions.teaching_plan`；发 `teaching_plan_ready` 事件（内部审计事件默认不下发前端）。
5. `DiscussionRunner(plan=...)`：`dispatch` 只从计划中的 Agent 序列选人；`agent_turn` 注入计划摘要 + 该 Agent 相关上下文。
6. 工具调用沿用现有 `ToolExecutor`（权限、Schema、超时、日志）。
7. `finalize`：按计划做质量检查；需要时生成整合答案；发布消息。
8. 任务结束后：记录学习证据（已有事件），提取经验候选（扩展教学维度），写评测记录（如为测试用例）。

---

## 7. 权限要求

| 数据 | 学生 | 教师 | 管理员 |
|---|---|---|---|
| 课程画像 | 只读（本专业已发布课程） | 读写本人课程 | 读写本校 |
| 知识点/先修 | 只读（已审核 + 本专业/已选课程） | 只读同左 | 读写 |
| 学情证据 | 仅本人 | 仅本人负责课程的学生 | 本校 |
| 教学经验 | 只读 active（匹配课程） | 读 + 提候选 | 审核/发布 |
| 评测记录 | 不可见 | 不可见（除本人课程汇总） | 可见 |

强制点：`teaching_context_service` 与所有新工具 handler 内部再校验一次，不依赖路由层。

---

## 8. 异常处理

| 场景 | 行为 |
|---|---|
| 课程画像缺失 | 继续，`profile_completeness=0`，计划标注 `limited_context`，不得编造课程目标 |
| 知识点无法识别 | 计划 `knowledge_points=[]`，策略退化为通用讲解；Mia 可调用检索补齐 |
| 先修关系未审核 | 只作为「候选关系」展示，不进入确定性诊断 |
| 证据不足 | `prerequisite_diagnosis=insufficient_evidence`，禁止输出「不会」 |
| Planner 异常 | 回退到「按问题关键词 + 参与者顺序」的旧调度，并标记 `planner_fallback=true` |
| 整合答案失败 | 保留各 Agent 原始发言，不伪造整合 |

---

## 9. 测试要求

- 第三轮：课程画像完整性、知识点级先修只取 approved、证据来源与置信度、跨用户学情拒绝、PPT 缺失降级。
- 第四轮：12 类问题分类、8 类策略、4 档深度、Agent 动态选择（含只派 1 人/2 人）、最终整合、Planner 回退。
- 第五轮：经验检索按课程隔离、低置信度不注入、过期不生效、Agent 不能改配置。
- 第六轮：60 条用例 + 规则/模型/人工评价 + 回归。
- 第七轮：八场景端到端。

---

## 10. 与现有代码的对应关系

| 现有 | 改造方式 |
|---|---|
| `agents/discussion.py` | 增加 `plan` 参数；`dispatch` 用 `plan.agent_sequence`；`_request_messages` 增加计划与 Agent 专属上下文；新增 `finalize` 节点 |
| `services/task_service.py` | 构建 TeachingContext + TeachingPlan，持久化，传给 Runner |
| `services/classroom_context.py` | 作为 TeachingContext 的 `ppt` 子块，不改现有行为 |
| `services/knowledge_search.py` | 复用 scope；新增 `knowledge_graph_service` 在其上封装 |
| `services/learning_service.py` | 保留统计；新增 `learning_evidence_service` 读取同一事实表 |
| `models/knowledge.py` | `KnowledgePoint` 增加 difficulty/importance/cognitive_level；`KnowledgeLink` 增加 confidence/review 字段 |
| `models/curriculum.py` | `CurriculumPrerequisite` 增加 status/confidence/evidence |
| `tools/registry.py` | 注册新工具；`personas/*.yaml` 增加权限 |
| `memory/experience.py` | 保持原逻辑；新增 `teaching_experience_service` 独立表 |
| `events/broker.py` | 新事件类型：`teaching_plan_ready`、`quality_check_completed`（内部事件不进前端） |

---

## 11. 风险

1. 现有讨论链路对 Prompt 依赖较重，注入过多上下文会挤占 token；必须做预算裁剪。
2. 知识点级关系需要人工审核，冷启动数据不足；必须有 `unknown` 兜底。
3. 真实学情数据稀疏，证据服务要能诚实返回「无证据」。
4. 三个 Agent 的 prompt 改动会影响既有测试（`test_capability.py` 对配置一致性敏感），需同步更新测试。
5. 真实模型评测受 API 与成本限制，必须区分「确定性测试」与「真实集成测试」。
