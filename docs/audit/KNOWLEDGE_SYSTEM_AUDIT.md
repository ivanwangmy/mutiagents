# KNOWLEDGE_SYSTEM_AUDIT — 课程与专业知识体系审计

> 依据：`app/models/{organization,curriculum,course,knowledge,resource}.py`、`app/services/{curriculum_parser,curriculum_service,knowledge_service,knowledge_search,mia_knowledge}.py`、`app/api/routes/{admin_curriculum,knowledge,courses}.py`
> 真实验证：用项目解析器解析已上传的《经济学（智能商务）2024版本科培养方案》

---

## 1. 真实数据模型清单

| 表 | 关键字段 | 真实作用 | 缺口 |
|---|---|---|---|
| `schools` | id, name, code | 学校 | — |
| `colleges` | school_id, name | 学院 | — |
| `majors` | school_id, college_id, name, degree, duration_years | 专业 | — |
| `curriculum_versions` | major_id, version_code, title, total_credits, objectives, graduation_requirements, source_file_id, parse_status, status(draft/pending_review/published/archived), published_at | 培养方案版本 | 无「审核人/审核意见」字段 |
| `curriculum_courses` | curriculum_version_id, course_code, name, category, credits, hours(总/理论/实验/上机/实践), suggested_term, status(pending/parsed/confirmed), uncertain_fields, source_evidence, source_page | 培养方案课程 | 无课程定位/目标/重点难点/教学方式/评价方式 |
| `curriculum_prerequisites` | curriculum_course_id, prerequisite_course_id, source(parsed/manual), note | 课程级先修 | 无审核状态、无置信度、无证据页码 |
| `courses` | school_id, major_id, curriculum_version_id, curriculum_course_id, teacher_id, name, term, class_name, status | 实际开课 | 与课程画像无关联 |
| `course_members` | course_id, user_id, member_role, left_at | 课程成员 | — |
| `knowledge_sources` | school_id, major_id, curriculum_version_id, course_id, file_id, title, source_type, review_status(pending/approved/rejected), parse_status | 知识来源 | — |
| `knowledge_chapters` | source_id, course_id, title, ordinal, page_from, page_to | 章节 | 无「章节教学目标/难点」 |
| `knowledge_points` | school_id, major_id, course_id, curriculum_course_id, source_id, chapter_id, name, definition, content, formulas, cases, misconceptions, source_page, status(draft/approved) | 知识点 | 无「难度/重要度/认知层级」；导入时 `course_id` 为空 |
| `knowledge_links` | from_point_id, to_point_id, relation_type, evidence, status(candidate/approved/rejected) | 知识点关系 | 只有课程级自动生成；知识点级靠手工 |
| `knowledge_chunks` | source_id, chapter_id, knowledge_point_id, course_id, content, page, chunk_index | 检索切片 | 无向量字段（语义检索为字符 n-gram 近似） |
| `files` / `stored_files` | storage_key, sha256, mime, size | 原件存储 | — |
| `presentations` / `slides` | presentation_id, slide_index, title, text_content, blocks, notes | 课件与页内容 | 未与知识点建立显式关联 |

> 结论：课程/培养方案/知识点/关系/切片的**底座是真实存在**的；缺的是「课程画像」「知识点级先修」「掌握证据」三类实体。

---

## 2. 真实导入链路

```
管理员上传 PDF/DOCX/XLSX
  → services/curriculum_service.save_source_file()  原件永久保存 + sha256
  → parse_version_with_file() → curriculum_parser.parse_curriculum_file()
  → apply_parsed()  写 curriculum_courses(status=pending) + curriculum_prerequisites
  → 管理员逐门确认 status=confirmed
  → publish_version()  要求全部课程 confirmed
  → knowledge_service.import_curriculum()  生成 knowledge_source(approved)
       每门课 = 1 个 knowledge_chapter + 1 个 knowledge_point（名称=课程名）
       课程级先修 = knowledge_link(relation_type=prerequisite, status=approved)
```

关键代码：`curriculum_service.py:125-286`、`knowledge_service.py:395-549`。

### 2.1 真实解析能力（`curriculum_parser.py`）

- 支持 PDF / DOCX / XLSX；只提取可识别字段，无法识别的写入 `uncertain_fields`。
- 提取：专业名称、总学分、学制、学位、培养目标、毕业要求、课程名称/编号/类别/学分/学时/建议学期/简介/先修课程/页码。
- 不做：知识点抽取、章节抽取、课程目标抽取、先修关系语义校验。

### 2.2 真实解析结果（已上传培养方案）

| 指标 | 值 |
|---|---|
| 专业 | 经济学（智能商务） |
| 总学分 / 学制 / 学位 | 175 / 4 年 / 经济学学士 |
| 课程数 | 73 |
| 含先修的课程 | 31 |
| 类别分布 | 专业选修 24、公共基础 18、专业必修 17、学科基础 9、实践 5 |
| 警告 | 0 |

抽样先修（真实输出，未做人工修正）：

```
高等数学 B 下 ← 高等数学 B 上
线性代数 ← 高等数学 B 上
概率论与数理统计 B ← 线性代数
经济优化理论 ← 高等数学 B 下, 概率论与数理统计 B
计量经济学 ← 宏观经济学, 统计学 B
商务数据分析 ← 数字经济数据库原理, 概率论与数理统计 B
宏观经济学 ← 城市与区域经济学 C   ← 可疑
数据结构 ← 数字经济数据库原理     ← 可疑（应为先修基础而非相反）
```

**问题**：先修列按文本匹配，存在方向/对象误配；`curriculum_prerequisites` 无审核状态，无法阻止错误关系进入已发布版本。

---

## 3. 知识检索的真实实现

`services/knowledge_search.py`：

- 权限 scope：管理员全校；普通用户 = 本人所属专业 + 已加入课程（`knowledge_search.py:47-79`）。
- 可见条件：`KnowledgeSource.review_status == "approved"` + 培养方案必须 `published`（`knowledge_search.py:82-127`）。
- 知识点必须 `status == "approved"`。
- 关系只使用 `KnowledgeLink.status == "approved"`（`knowledge_search.py:228`）。
- `course_id` 过滤通过 `KnowledgePoint.curriculum_course_id == Course.curriculum_course_id` 映射（`knowledge_search.py:355-371`）。
- 语义检索为字符 n-gram 近似，非神经网络向量；`pgvector` 可选但未在本机验证。

`services/mia_knowledge.py:compact_hit()` 把检索结果压缩为 Agent 可读结构（来源、章节、页码、`related_points`）。

**结论**：检索链路是真实的、带权限的、带来源的；但它只回答「知识库里有什么」，不回答「这个学生缺什么」。

---

## 4. 已实现 / 部分实现 / 未实现

### 已实现
- 学校/学院/专业/培养方案版本/课程/课程成员。
- 培养方案三格式解析、原件留存、逐门确认、发布前校验。
- 知识来源审核、章节、知识点、关系审核、切片检索、按权限与发布状态过滤。
- 课程级先修导入为知识点关系（`prerequisite`）。

### 部分实现
- 知识点级先修：表支持，流程不支持。
- 跨课程关联：可手工建候选关系，无自动发现、无批量审核。
- 知识点与课件：`presentations/slides` 与知识点无显式外键，只能靠文本检索。

### 未实现
- `CourseProfile`（课程类型/定位/目标/核心领域/重点难点/教学方式/实践程度/先修/后续/评价方式）。
- 知识点难度、重要度、认知层级（记忆/理解/应用/分析/评价/创造）。
- 知识点级先修查询服务与工具。
- 知识点与学习事件的可靠绑定（见 §5）。
- 关系置信度与「待核实」状态。

---

## 5. 关键缺陷：知识点无法被提问标注

- 导入培养方案时创建的 `KnowledgePoint` 只写 `curriculum_course_id`，`course_id` 为空（`knowledge_service.py:476-489`）。
- 学情采集 `_match_knowledge_point()` 查询条件是 `KnowledgePoint.course_id == course_id`（`learning_service.py:129-134`）。
- 结果：**通过培养方案导入的知识点永远不会被提问事件命中**，`LearningEvent.knowledge_point_id` 长期为空。
- 影响：后续「学生知识掌握证据」「先修诊断」没有可靠的知识点维度事实源。

同样的映射问题在 `knowledge_search.py` 已通过 `curriculum_course_id` 兜底（`knowledge_search.py:355-371`），说明修复方向明确，只是学情侧未同步。

---

## 6. 可复用模块

| 模块 | 复用方式 |
|---|---|
| `curriculum_parser.py` | 不重写解析；在其结果上补课程画像与关系审核 |
| `curriculum_service.apply_parsed()` | 增加「先修关系待核实」标记，不破坏现有发布流程 |
| `knowledge_service.import_curriculum()` | 扩展为「课程 → 章节 → 知识点」三级导入；补齐 `course_id` |
| `knowledge_search.search_knowledge()` | 新增 `CourseProfile` 查询与先修查询时复用同一 scope |
| `mia_knowledge.compact_hit()` | 作为先修查询工具的输出格式基线 |
| `knowledge_links` | 作为知识点级先修的唯一事实表，新增 `difficulty/confidence/review_status` 字段 |

---

## 7. 对第三轮的明确要求（审计结论）

1. 新增 `CourseProfile`，字段覆盖轮次要求，允许「未知」而不是编造。
2. 在 `KnowledgePoint` 上补 `course_id`，并回填历史数据（迁移中按 `curriculum_course_id → courses.curriculum_course_id` 映射）。
3. 新增知识点级先修关系（复用 `knowledge_links`，`relation_type=prerequisite`），必须带 `evidence` 与 `status`，未审核不得当作事实。
4. 新增「学生知识掌握证据」服务：只从 `learning_events`、`assessment_results` 派生，保留来源、时间、置信度，明确区分「修读/接触/做对/重复错」。
5. 新增 `TeachingContext` 装配服务：最小必要、后端权限过滤、不信任前端提交的学生身份。
6. 新增先修查询服务 + 工具（优先给 Mia），返回结构化结果与 `unknown`。
