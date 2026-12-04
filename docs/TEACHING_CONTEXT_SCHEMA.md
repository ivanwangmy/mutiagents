# TEACHING_CONTEXT_SCHEMA — 统一教学上下文规范

> 目标：在不破坏现有 `AgentContext`（工具运行时 contextvar）的前提下，新增真正的教学上下文 `TeachingContext`。
> 原则：最小必要、后端装配、权限先行、证据可追溯、事实与推断分离。

---

## 1. 现状与差距

| 现有 | 位置 | 差距 |
|---|---|---|
| `AgentToolRuntime` | `app/core/agent_context.py` | 只有 conversation_id/task_id/agent_id，是工具运行时参数，不是教学上下文 |
| `ClassroomContext` | `app/services/classroom_context.py` | 只有 PPT 页与检索命中 |
| 讨论 Prompt | `agents/discussion.py:412-436` | 只有问题 + 最近 8 条消息 |

结论：新增 `TeachingContext`，把课堂 PPT 上下文作为其 `ppt` 字段复用。

---

## 2. 数据结构

```python
@dataclass(slots=True)
class TeachingContext:
    # 身份与场景（后端解析，不接受前端传入）
    user_id: str
    user_role: str                      # student / teacher / platform_admin
    scene: str                          # classroom / discussion / design
    conversation_id: str
    task_id: str | None

    # 课程与培养方案
    course: CourseRef | None            # id, name, term, teacher_id, class_name
    curriculum: CurriculumRef | None    # version_id, version_code, title, status
    profile: dict | None                # CourseProfile 摘要 + completeness

    # 知识点
    chapter: ChapterRef | None          # id, title, ordinal
    knowledge_points: list[PointRef]    # id, name, chapter, source, page, status
    prerequisites: list[RelationRef]    # 只含 approved；含 candidate 时单独标记
    successors: list[RelationRef]
    related: list[RelationRef]

    # 学情证据（仅当前有权访问的学生）
    student_id: str | None
    evidence: list[EvidenceItem]
    evidence_summary: dict              # per kp: counts/verdict/confidence
    evidence_window_days: int

    # 课堂
    ppt: dict | None                    # ClassroomContext.to_dict()

    # 教学偏好与经验
    preference: dict                    # 显式偏好 + 默认 auto
    experiences: list[dict]             # 已验证教学经验（按课程/知识点过滤）

    # 元信息
    assembled_at: str
    context_version: str
    limits: dict                        # 裁剪预算与实际使用量
    warnings: list[str]                 # 缺失/降级说明
```

### 2.1 子结构

| 结构 | 字段 |
|---|---|
| `CourseRef` | id, name, term, teacher_id, class_name, major_id |
| `CurriculumRef` | version_id, version_code, title, status, published_at |
| `ChapterRef` | id, title, ordinal, page_from, page_to |
| `PointRef` | id, name, chapter_id, chapter_title, course_id, curriculum_course_id, status, source_page, difficulty |
| `RelationRef` | from_point_id, to_point_id, relation_type, evidence, status, confidence, source |
| `EvidenceItem` | id, type(question/quiz/homework/self_report/feedback), knowledge_point_id, correct, score_ratio, confidence, occurred_at, source_table, source_id, preview |

---

## 3. 装配算法（最小必要）

```
输入：user, conversation, question, classroom_ctx?
1. 解析会话 → course_id / classroom_session_id / purpose
2. 解析课程 → Course + CurriculumVersion（必须 published，否则 curriculum=None）
3. 解析知识点：
   a. 若课堂有当前页 → 用课件页标题/正文匹配知识点（仅 approved）
   b. 否则用 knowledge_search.search_knowledge(query=question, course_id=...) 取 top 3
   c. 仍无 → knowledge_points=[]（不猜）
4. 解析先修/后续/关联：只取 KnowledgeLink.status=approved，最多各 5 条
5. 解析学生：
   a. 学生本人 → student_id = user.id
   b. 教师 → 仅当提问指定学生且该学生属于其课程；否则 student_id=None（不注入他人学情）
6. 证据：learning_evidence_service.collect(student_id, course_id, point_ids, days=90)
7. 偏好：LearnerPreference(user, course) 或默认 auto
8. 经验：teaching_experience_service.retrieve(course_id, point_ids, question, limit=3)
9. 裁剪：按 token 预算从低优先到高优先丢弃（related → successors → experiences → evidence 明细）
10. 计算 context_version = sha1(course:version:point_ids:evidence_ids:ppt_page)
```

裁剪优先级（保留顺序）：身份/课程 > 当前知识点 > 先修 > 证据摘要 > PPT 当前页 > 经验 > 关联知识 > 证据明细。

---

## 4. 按 Agent 渲染（差异化）

`render_for_agent(context, agent_id) -> str`

| Agent | 注入内容 |
|---|---|
| Alex | 课程/章节、知识点定义与来源、先修链（approved）、必须成立的条件、PPT 当前页 |
| Mia | 课程画像摘要、知识点关系、学情证据摘要（分类型）、教学偏好、已验证经验 |
| Ethan | 当前知识点、常见误区（`KnowledgePoint.misconceptions`）、学生可能卡点、反例素材 |

公共块（三者都有）：当前问题、教学计划摘要（问题类型/深度/策略）、公开讨论转录、协作协议。

禁止注入：其他学生的证据、未审核关系、未审核知识点、原始测评明细中的他人数据。

---

## 5. 权限要求

| 校验 | 位置 | 规则 |
|---|---|---|
| 会话成员 | `teaching_context_service` | 用户必须在 `conversation_participants` 或课程成员中 |
| 课程可见 | 同上 | 学生：已加入课程；教师：本人授课；管理员：本校 |
| 学情 | 同上 | 学生仅本人；教师仅本人课程学生；管理员本校 |
| 知识点/关系 | 同上 | `status=approved` + `review_status=approved` 的来源 |
| 经验 | 同上 | `review_status=active` + 课程/知识点匹配 |

后端二次校验，不信任前端提交的 student_id / course_id / 权限字段。

---

## 6. 执行流程与持久化

1. `task_service.run_task()` 在构建 `ClassroomContext` 后调用 `build_teaching_context()`。
2. 上下文写入 `task_executions.teaching_context`（JSON），恢复任务时复用同一快照。
3. `TeachingPlan` 写入 `task_executions.teaching_plan`。
4. SSE 只下发用户可见摘要（如「已识别知识点」），完整上下文仅内部审计。

---

## 7. 异常与降级

| 情况 | 行为 |
|---|---|
| 课程不存在/已删除 | `course=None`，`warnings+=["课程上下文缺失"]`，仍可回答通用问题 |
| 培养方案未发布 | `curriculum=None`，不使用未发布知识 |
| 知识点识别为空 | `knowledge_points=[]`，计划标记 `needs_retrieval=true` |
| PPT 缺失 | `ppt=None`，不注入课件断言 |
| 证据为空 | `evidence=[]`，`verdict="no_evidence"` |
| 超预算 | 按裁剪顺序丢弃并写 `limits.dropped` |

---

## 8. 测试要求

1. 学生 A 无法获得学生 B 的证据（返回 403/空 + 审计日志）。
2. 教师只能获得自己课程的学生证据。
3. 未审核知识点/关系不进入上下文。
4. 课程画像缺失时 `completeness=0` 且不编造。
5. 同一问题在课堂/自由讨论两种场景下 `scene`、`ppt` 正确。
6. 超长上下文触发裁剪且关键字段（课程、知识点、先修）保留。
7. `context_version` 在相同输入下稳定、在证据变化后变化。

---

## 9. 与现有代码对应

| 现有 | 关系 |
|---|---|
| `ClassroomContext` | 作为 `TeachingContext.ppt`，不改其实现 |
| `knowledge_search.search_knowledge` | 知识点识别复用 |
| `models/course.py`、`curriculum.py`、`knowledge.py` | 数据来源 |
| `services/learning_service.py` | 证据的事实源（`learning_events`、`assessment_results`） |
| `task_executions` | 新增 `teaching_context`、`teaching_plan` JSON 列（Alembic） |
