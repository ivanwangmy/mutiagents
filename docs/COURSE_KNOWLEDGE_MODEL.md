# COURSE_KNOWLEDGE_MODEL — 课程画像与专业知识网络

> 目标：在现有培养方案/知识中心之上扩展课程画像、知识点级关系与证据绑定，不重复建设课程实体。

---

## 1. 复用与新增

### 复用（不新建）

| 实体 | 位置 |
|---|---|
| School / College / Major | `models/organization.py` |
| CurriculumVersion / CurriculumCourse / CurriculumPrerequisite | `models/curriculum.py` |
| Course / CourseMember | `models/course.py` |
| KnowledgeSource / Chapter / Point / Link / Chunk | `models/knowledge.py` |

### 新增（`app/models/teaching.py`）

| 实体 | 目的 |
|---|---|
| `CourseProfile` | 课程画像 |
| `KnowledgeEvidence` | 学生知识掌握证据 |
| `TeachingExperience` | 教学经验库 |
| `LearnerPreference` | 教学偏好 |
| `EvaluationRecord` | 评估记录（第六轮） |

### 字段扩展（Alembic）

| 表 | 新增列 | 理由 |
|---|---|---|
| `knowledge_points` | `difficulty`(1-5)、`importance`(1-5)、`cognitive_level`(remember/understand/apply/analyze/evaluate/create)、`course_id` 回填 | 先修诊断与教学深度需要 |
| `knowledge_links` | `confidence`(0-1)、`scope`(course/knowledge_point)、`version` | 关系可信度与版本 |
| `curriculum_prerequisites` | `status`(candidate/approved/rejected)、`confidence`、`evidence` | 先修关系审核，禁止未审核关系当事实 |
| `task_executions` | `teaching_context` JSON、`teaching_plan` JSON | 上下文/计划快照，支持恢复与审计 |

---

## 2. CourseProfile 设计

```python
class CourseProfile(Base, TimestampMixin):
    __tablename__ = "course_profiles"
    id: str
    school_id: str
    major_id: str
    curriculum_version_id: str
    curriculum_course_id: str          # 唯一：一门培养方案课程一份画像
    course_id: str | None              # 可选：绑定实际开课
    course_type: str                   # 理论/实践/理论+实践/未标注
    positioning: str | None            # 课程定位
    objectives: list                  # 课程目标（逐条）
    core_domains: list                # 核心知识领域
    key_points: list                  # 教学重点
    difficult_points: list            # 教学难点
    teaching_methods: list            # 典型教学方式
    practice_level: str               # none/low/medium/high
    assessment_methods: list          # 评价方式
    follow_up_course_ids: list        # 后续课程（可空，来自先修反向）
    source_evidence: dict             # 来源：培养方案页码/简介/人工录入
    completeness: float               # 0-1，真实计算
    status: str                       # draft / approved
    updated_by: str | None
```

### 2.1 完整性计算

```
必填 9 项：course_type, positioning, objectives, core_domains,
          key_points, difficult_points, teaching_methods,
          practice_level, assessment_methods
completeness = 已填项 / 9
```

- 未填字段一律 `None`/空列表，**不得用模型补全**。
- `completeness < 0.5` 时，Planner 标记 `limited_profile=true`，教学策略退化为通用策略。

### 2.2 生成方式

1. 管理员手工维护（主）。
2. 从培养方案课程简介、课程类别、学时结构做**确定性推导**（只推导可推导字段）：

```
category=public_basic → course_type=理论
lab_hours/computer_hours/practice_hours > 0 → course_type=理论+实践
practice_hours/total_hours >= 0.3 → practice_level=high
```

3. 不调用模型生成课程目标/难点（避免虚构）；后续可由教师确认后写入。

### 2.3 接口

| 方法 | 路径 | 权限 |
|---|---|---|
| GET | `/api/course-profiles?curriculum_version_id=` | 登录用户（本校已发布） |
| GET | `/api/course-profiles/by-curriculum-course/{id}` | 同上 |
| PUT | `/api/course-profiles/by-curriculum-course/{id}` | 管理员 / 该课程授课教师 |
| GET | `/api/course-profiles/completeness?version_id=` | 管理员 |

---

## 3. 知识点级先修关系

### 3.1 关系类型（限定枚举）

| relation_type | 语义 | 方向 |
|---|---|---|
| `prerequisite` | 先修 | from=基础 → to=后续 |
| `successor` | 后续（可由 prerequisite 反向生成，不重复存储） | — |
| `related` | 相关知识 | 双向语义 |
| `cross_course` | 跨课程关联 | from/to 可跨课程 |
| `misconception_of` | 常见误区指向正确概念 | from=误区 → to=正确 |

### 3.2 写入规则

- 自动导入只允许写 `candidate`；`approved` 必须人工审核。
- `approved` 必须满足：两端知识点 `status=approved`、来源 `review_status=approved`、`evidence` 非空。
- 课程级先修导入为知识点级关系时，`evidence` 必须写明来源版本与页码。

### 3.3 查询语义

```
get_prerequisites(point_id, depth=1, approved_only=True)
get_successors(point_id)
get_related(point_id, cross_course=True)
get_course_prerequisites(curriculum_course_id)
diagnose(point_ids, evidence) -> per point: missing / insufficient_evidence / sufficient
```

- 未审核关系只在「教师/管理员视图」返回，并标记 `candidate`。
- 诊断结果必须区分「关系缺失」与「证据不足」。

---

## 4. 学生知识掌握证据

### 4.1 数据来源（只读现有事实）

| 来源 | 事件/表 | 可推断 | 不可推断 |
|---|---|---|---|
| 提问 | `learning_events.event_type=question` | 接触过某知识点 | 掌握/未掌握 |
| 测评 | `assessment_results` + `detail.knowledge_points` | 某知识点得分/错误 | 长期能力 |
| 作业 | 同上（type=homework） | 同上 | 同上 |
| 自述 | `learning_events.event_type=self_report` | 主观困难 | 客观掌握 |
| 反馈 | `learning_events.event_type=feedback` | 解释是否有帮助 | 掌握 |

### 4.2 KnowledgeEvidence

```python
class KnowledgeEvidence(Base):
    id, school_id, student_id, course_id
    knowledge_point_id: str | None
    evidence_type: str          # question/quiz/homework/self_report/feedback
    correct: bool | None
    score_ratio: float | None
    confidence: float           # 规则计算，见下
    source_table: str
    source_id: str              # 幂等键：UNIQUE(source_table, source_id, knowledge_point_id)
    occurred_at: datetime
    detail: dict                # 预览、错误点、测评标题
```

### 4.3 置信度规则（确定性）

| 证据 | confidence |
|---|---|
| 测评/作业某知识点正确 | 0.9 |
| 测评/作业某知识点错误 | 0.85 |
| 同知识点连续 2 次错误 | 0.95（重复错误） |
| 仅提问接触 | 0.2（只表示接触） |
| 自述困难 | 0.4 |
| 反馈 | 0.3 |

### 4.4 判定枚举（禁止二元「会/不会」）

| verdict | 条件 |
|---|---|
| `no_evidence` | 无任何证据 |
| `contacted_only` | 只有提问/反馈 |
| `mastery_evidence` | ≥1 次正确且无近期重复错误 |
| `struggling` | ≥2 次错误或最近一次错误 |
| `insufficient_evidence` | 证据来自其他课程/时间过久（>180 天） |

---

## 5. 执行流程（导入与回填）

```
迁移：
  1) 新增表与列
  2) 回填 knowledge_points.course_id：
     UPDATE knowledge_points kp
     SET course_id = c.id
     FROM courses c
     WHERE kp.curriculum_course_id = c.curriculum_course_id
  3) 为每门 curriculum_course 建 CourseProfile(draft, completeness 由确定性推导)
导入：
  培养方案发布 → import_curriculum()
    → 课程 → 章节（若原件有）→ 知识点
    → 课程级先修 → knowledge_link(candidate/prerequisite)
    → 管理员在知识中心审核为 approved
```

---

## 6. 权限

- 知识关系写：管理员；教师只能为自己的课程提交候选关系。
- 课程画像写：管理员 / 授课教师；学生只读。
- 证据读：学生本人；教师本人课程；管理员本校。
- 所有读接口写 `learning_access_logs`（延续现有审计）。

---

## 7. 异常

| 情况 | 行为 |
|---|---|
| 知识点无课程归属 | 允许存在，但检索与证据查询跳过 |
| 关系指向未审核知识点 | 拒绝 `approved`，保持 `candidate` |
| 课程画像与培养方案版本不一致 | 返回 `version_mismatch` 警告，不自动修正 |
| 证据来源已删除 | 证据保留快照，标记 `source_deleted=true` |

---

## 8. 测试

1. 课程画像完整性计算正确；缺字段不编造。
2. 知识点级先修只返回 approved；candidate 不得进入诊断。
3. 重复错误生成 `struggling`，单次提问只生成 `contacted_only`。
4. 跨学生查询被拒绝。
5. 课程/培养方案版本不一致有警告。
6. 回填后 `learning_service._match_knowledge_point` 能命中导入知识点。

---

## 9. 与现有代码对应

| 现有 | 动作 |
|---|---|
| `models/knowledge.py` | 增加 3 个知识点字段 + 2 个关系字段 |
| `models/curriculum.py` | 先修关系增加审核字段 |
| `services/knowledge_service.py` | 导入时写 course_id、候选关系、画像草稿 |
| `services/learning_service.py` | 修复匹配逻辑（course_id 或 curriculum_course_id） |
| `services/knowledge_search.py` | 无需改检索，新增图谱查询服务复用 scope |
| `alembic/versions` | 新增一个迁移 |
