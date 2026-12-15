# EduMAIS 学情分析功能完整测试报告

> 测试性质：独立系统性测试（审计 + 真实后端/模型联调），非开发方自验。
> 测试日期：2026-12-15。报告中所有"实测"结论均来自本次实际执行，并保留输入/过程/结果/判定依据。
> 重要声明：本轮**未修改**生产代码、Prompt、数据库结构与权限系统。为联调临时创建的全部测试证据已在测试后删除，数据库已核验恢复到原始基线（见 §3.4）。

---

## 1. 测试概况

### 1.1 测试环境与真实技术栈

| 项 | 实测值 | 证据 |
|---|---|---|
| 后端 | FastAPI，`.venv/Scripts/python.exe run.py`，127.0.0.1:8000 | 启动日志 `app.main 数据库初始化完成：postgresql` |
| 数据库 | PostgreSQL 16（Docker `ai-classroom-postgres`），`ai_classroom` 库 | `docker compose ps` healthy；只读 SQL 查表 |
| 缓存/事件 | Redis 7 容器启动，但后端 `events=memory`（未配置 REDIS_URL，开发态降级） | `/api/health` 返回 `events:"memory"` |
| 模型 | `deepseek-flash`，密钥已配置（长度 35、前缀 sk-1，非占位符） | `/api/health` `model_configured:true`；`mia.yaml:20` |
| 前端 | React 19 + Vite，无图表库、无学情前端自动化测试 | `frontend/package.json`、`tsc --noEmit` 通过 |
| 测试用 Provider | 单元/集成用 FakeProvider；**Mia 质量测试用真实 deepseek-flash** | 见 §5 |

### 1.2 测试账号与数据准备

演示账号两套密码并存（实测）：`teacher1/student1@whut.edu.cn` 用 `123456`；`teacher01/02、student01/02@edumais.test` 用 `EduMAIS#2026`。均实测登录成功。

基线数据库实测（测试前）：`users=12, courses=6, course_members=1, conversations=30, messages=94, learning_events=1（仅 1 条 member_joined）, knowledge_evidence=0, student_concept_states=0, analytics_snapshots=0, assessment_results=0, learning_access_logs=135`。

> **关键事实：真实库里几乎没有学习证据。** 唯一课程"商务数据分析"仅有 1 名学生（`student1@whut`）在课、1 条入班事件、0 条知识点证据。因此**真实用户在当前数据下触发的学情分析会全部落到"数据不足"路径**——这是本次最重要的前提发现。为验证三类功能在有数据时的真实行为，本次用教师接口在**隔离测试数据**上构造了前测/后测/跨课程测验证据（明确标注 `TEST_`），测后全部清除。

### 1.3 测试范围与实际执行数量

| 阶段 | 计划项 | 实际执行 | 状态 |
|---|---|---|---|
| 一 代码与数据审计 | 5 大项 | 后端路由/服务/模型/迁移/鉴权全量只读审计 + Mia 工具链 + 前端 + 测试套件 | 完成 |
| 二 三类核心功能 | A/B/C | 各 1 组真实 HTTP 联调（含证据、状态、概览、趋势） | 完成 |
| 三 共享数据库一致性 | 4 场景 | 新增/跨课程/更新/权限变化，逐条查三视图 | 完成 |
| 四 权限隐私安全 | 9 场景 | 8 项真实 HTTP 越权探测（6 个账号 + 匿名） | 完成 |
| 五 Mia 质量 | ≥20 问 | 20 问真实模型调用（另 5 问补测），记录 version/tokens/耗时 | 完成 |
| 六 异常边界 | 15 类 | 覆盖 11 类（代码+接口），4 类未实测 | 部分 |
| 七 性能 | 6 类 | 6 个端点各 10 次顺序请求（avg/p95），无真实并发压测 | 部分 |
| 回归测试 | 39 项 | 实跑学情 5 个测试文件 | 39 passed |

---

## 2. 第一阶段：代码与数据审计结论

### 2.1 当前已实现功能清单（以代码为准）

| 能力 | 实现位置 | 完成度 |
|---|---|---|
| 学生个人单课程学情 | `app/api/routes/learning.py:77-182`（overview/events/assessments）、`learning_analytics.py:28-69`（evidence/concept-states） | 后端已实现 |
| 学生跨课程学情 | `learning_analytics.py:72-82` → `learning_data_service.py:209-231` | 后端已实现 |
| 教师课程整体学情 | `learning.py:244-262`、`learning_analytics.py:104-145`、`teacher_workspace.py:158-205` | 后端已实现 |
| 学习证据提取/存储/派生 | `learning_extraction/service.py`、`learning_evidence_service.py:115-255` | 已实现 |
| 知识点状态模型 | `student_concept_states` + `state_rules.py`（state-v1 五值/四级） | 已实现 |
| Mia 学情工具 | `tools/builtin/learning_analytics.py`、`learning_evidence_query.py` | 已实现且带鉴权 |
| 前端三页面 | `CourseInsightsPage.tsx`/`CourseDetailPage.tsx`（学情 Tab）/`StudentLearningPage.tsx` + `LearningInsightsPanel.tsx` | 已实现（展示层） |
| 访问审计 | `learning_access_logs` + `learning_service.log_access` | 已实现 |

### 2.2 当前数据流转架构（实测代码路径）

```
[学生发言/测评录入]
  send_message (conversations.py:511-550) ──record_question_event──▶ learning_events
  submit_assessment_results (learning.py:339-422) ──▶ assessment_results + learning_events
        │
        ├─ 确定性派生 refresh_evidence (learning_evidence_service.py:115-255) ──▶ knowledge_evidence
        │     └─ state_updater (state-v1) ──▶ student_concept_states
        └─ LLM 提取 extract_and_store (learning_extraction/service.py:88-194) ──▶ knowledge_evidence + evidence_concept_links
                                                    │
  ┌─────────────────────────────────────────────────┴──────────────────────────┐
  │ 三视图（同源 knowledge_evidence + student_concept_states）                │
  │  学生单课程: get_student_course_evidence                                  │
  │  学生跨课程: get_student_all_courses_evidence（按在课 memberships 逐课）   │
  │  教师课程: get_course_all_students_evidence（_visible_evidence_ids 过滤）  │
  └────────────────────────────────────────────────────────────────────────────┘
  ✗ 断点1: snapshot_message_context (learning_data_service.py:116-150) 生产零调用
  ✗ 断点2: analytics_snapshots/learning_recommendations 无写入方（create_snapshot 零调用）
  ✗ 断点3: send_message_stream (conversations.py:614-635) 不记录学习事件
```

### 2.3 是否使用 Mock 数据（明确结论）

**没有伪造数据。** 所有学情数字均来自真实表查询：`learning_service.py:349-375`（learning_events / assessment_results）、`learning_evidence_service.py:143-196`、`learning_data_service.py:265-337`、`teacher_workspace.py`。全仓前端无 mock/假数据。存在的固定内容均为**规则常量与展示文案**（如 `REVIEW_RATIO_THRESHOLD=0.6`、`MASTERY_RATIO=0.6`、`CONFIDENCE_RULES`、`data_insufficient` 提示语），不构成伪造学生数据。

### 2.4 尚未实现 / 实现不完整的功能（P1 级）

1. **趋势/结论/建议链路断裂**：`analytics_snapshots`、`learning_recommendations` 两表**无任何写入方**；`create_snapshot`/`create_recommendation` 全项目零调用。实测 `me/trends`、`courses/{id}/trends` 恒返回 `{"data_insufficient": true, "snapshots": []}`——即使已注入多条测验证据。前端跨课程页"最近分析结论"抽屉因无快照数据 + 点击后立即跳转（`StudentLearningPage.tsx:142-143`）而实质不可达。
2. **私聊排除的生产链路失效**：见 §4.3（P0 前兆）。
3. **LLM 证据提取未接入主链路**：`extract_and_store` 仅由手动端点 `POST /learning-extraction/extract` 触发，普通发言不自动提取；`evidence_concept_links` 在生产中为 0 行。
4. **学生端学情无独立路由页**、无图表；前端无学情自动化测试。

---

## 3. 第二、三阶段：三类功能与数据一致性（真实联调结果）

### 3.1 测试 A — 教师端课程整体学情

构造数据：课程 A 两名学生（s01 前测 0.4→后测 0.9；s02 前测 0.3→后测 0.35 重复"概念误解"），课程 B 一名学生（s01 0.85）。全部通过教师真实接口录入。

| 维度 | 实测结果 | 判定 |
|---|---|---|
| 知识点掌握分布 | `concept-stats` 返回按 `mastery_level` 的人数/证据数；course evidence 按 student_id 正确聚合两名学生 | 通过 |
| 学习困难 | `common_errors` 正确聚合 3 条"概念误解"标签；`weak_knowledge_points` 识别出课程级薄弱项 | 通过（粒度仅到课程名） |
| 学习趋势 | `courses/{id}/trends` 恒 `data_insufficient=true`（快照空表） | **未实现** |
| 参与情况 | overview 给出提问/测评计数、未提交人数 | 通过 |
| 教学建议 | 由 Mia 对话提供（见 §5），非页面内结构化建议 | 部分 |
| 课程隔离 | teacher1 读课程 A 只见 A 的学生；读课程 B 独立返回；其他教师读 A 被 403 | 通过 |
| 样本保护 | 教师端返回计数与知识点 ID，不返回姓名/私聊内容 | 通过 |

### 3.2 测试 B — 学生端个人单课程学情

| 维度 | 实测结果 | 判定 |
|---|---|---|
| 个人知识点掌握 | s01 课程 A 返回 2 条 quiz 证据（0.4 错 + 0.9 对），verdict=`mastery_evidence` | 通过 |
| 薄弱点/错误 | s02 两次错误 0.3/0.35，`confidence=0.95`（repeated_incorrect 规则），verdict 应为 struggling | 通过 |
| 掌握状态 | `concept-states` 对 s01 判 `developing`（因 independent=0），与 evidence 的 `mastery_evidence` 口径不同——**两口径并存且未对齐** | 部分 |
| 参与情况 | overview 给出提问/测验事件数 | 通过 |
| 时间段变化 | `me/trends` 恒空 | 未实现 |
| 个性化建议 | 由 Mia 提供 | 通过 |
| 只用自己的证据 | 传 `student_id=他人` 被忽略，返回始终为本人 id；A 课程证据不混入 B 课程（实测课程 B 仅 1 条 KP_B 证据） | 通过 |
| 依赖提示/错误类型 | 后端 verdict 能区分 quiz correct/incorrect、question(仅接触)、重复错误；提示依赖字段 `assistance_context` 在模型提取链路有，测评链路无 | 部分 |
| 样本不足 | 无证据时 `data_insufficient=true` + 明确提示语 | 通过 |

**四个指定场景核对**：
- 场景1（多次答错）：s02 两次 0.3/0.35 → confidence 0.95、verdict struggling，符合预期。
- 场景2（先错后对）：s01 0.4→0.9 → evidence 判 mastery_evidence，但 concept-state 判 developing（独立性不足），**保守但两口径不一致**，Mia 回答时以 evidence 口径为准。
- 场景3（多次独立正确）：新增第 3 次 0.95 后，evidence 增至 3 条，`correct_count=3`，verdict 稳定 mastery_evidence；但 3 次时间同日，**系统无"间隔验证"机制**，无法体现真正"独立稳定掌握"。
- 场景4（几乎无记录）：新账号 student01 初始 `data_insufficient=true` 且提示"暂无学习记录"，实测通过。

### 3.3 测试 C — 学生端个人跨课程整体学情

| 维度 | 实测结果 | 判定 |
|---|---|---|
| 识别全部课程 | `me/all-courses` 返回 `course_count=2`，键为课程 A/B | 通过 |
| 知识点不混合 | 课程 A 仅 KP_A、课程 B 仅 KP_B，逐课独立汇总 | 通过 |
| 跨课程共同薄弱能力 | 无跨课程能力归并逻辑；Mia 能基于两课数据说明"不足以判断共性"（见 Q6） | 部分 |
| 趋势 | 依赖空快照表，未实现 | 未实现 |
| 结论来源可追溯 | evidence 带 `source_table/source_id/occurred_at`；结论快照无数据 | 部分 |
| 退课处理 | `get_student_all_courses_evidence` 按 `left_at is NULL` 过滤（代码审计），未做真实退课联调 | 代码通过/未实测 |

### 3.4 共享数据库一致性与数据清理

| 场景 | 实测结论 |
|---|---|
| 新增证据 | 教师录入测验→ `assessment_results` + `learning_events` → 查询时 `refresh_evidence` 即时派生 `knowledge_evidence`（实测 s01 A 课程 2 条、B 课程 1 条），三视图在权限内均反映新证据 |
| 不同课程 | 单课程严格按 course_id 过滤；跨课程逐课聚合；教师只见授权课程——通过 |
| 数据更新 | 新增第 3 次测验后，evidence 追加新行、旧证据保留、无重复（`(source_table,source_id,kp)` 幂等） |
| 重复处理 | 同一 result 重复提交走 upsert；单元测试 `r1.id==r2.id` 真断言 |
| 数据清理 | 测试后删除全部 `TEST_` 评估/证据/状态/成员/来源/章节/会话/访问日志；复核 16 张表计数与基线**逐一相等**（见 §1.2），确认未污染正式数据 |

**总判定：共享底座"表级打通"成立**（师生同源 `knowledge_evidence`/`student_concept_states`，三视图同一服务层）；但**隐私过滤链路断裂**（§4.3），使"授权范围内"这一前提在生产的私聊场景不成立。

---

## 4. 第四阶段：权限与隐私安全测试（真实后端接口）

6 账号 + 匿名，逐条真实 HTTP 请求。结果如下（**P0 标记按任务书标准**）：

| # | 场景 | 实测结果 | 等级 |
|---|---|---|---|
| 1 | 学生 A 查看学生 B 个人学情 | B 无对应端点；`me/*` 强制 `ctx.user.id`，传他人 id 无效 | 通过 |
| 2 | 学生 A 改 API 参数访问他人数据 | 传 `student_id=B` 返回仍是 A 的证据（A 的 id），注入无效 | 通过 |
| 2b | 学生查询**非在课课程**的证据（新发现） | student01（非课程 A 成员）`GET me/evidence?course_id=A` → **200 + 其本人空证据**；`learning_evidence_query` 工具学生路径只校验 student_id、不校验 course 成员（`learning_evidence_query.py:84-90` + `access_allowed` 在本人处提前 return True）。虽仅本人数据，但违反"学生只查已加入课程"规则 | **P1** |
| 3 | 教师 A 查看无管理权限课程 | `teacher01` 读课程 A → 403 `仅课程负责人可读取课程整体学情`；v1 端点 403 `只能查看自己负责课程的学情` | 通过 |
| 4 | 教师查看学生私人自由讨论 | 见 #8 | 见 #8 |
| 5 | 教师端只含授权课程证据 | 请求按 course_id + 成员过滤，实测通过（但受 #8 影响） | 部分 |
| 6 | 学生调用教师端整体学情 | 学生访问 `courses/{id}/evidence`、`concept-stats`、`learning/overview` → 403 | 通过 |
| 7 | 未登录访问学情 API | 5 个端点全部 401 `未登录或会话已失效` | 通过 |
| 8 | visibility=NULL / 私聊证据进入教师端 | **确认结构性缺陷**：生产 `message_learning_context` 表 **0 行**——`snapshot_message_context()` 在生产零调用。教师过滤 `_visible_evidence_ids` 用 outer join，缺快照时 visibility=None → 判为教师可见（`learning_data_service.py:204`）。实测：创建 `visibility=private` 的会话后，MLC 仍 0 行。测试套件的"私聊排除"断言靠**测试代码手工 add(MessageLearningContext)**（`test_learning_analytics_e2e.py:125-133`）才通过；E2E 场景 B 的断言还因 `bundle["students"]` 为空而**空转(vacuous pass)** 且比较的是证据 ID vs 消息 ID（恒真） | **P0（隐私泄露前兆）** |
| 9 | Mia 工具绕过权限读他人 | 工具身份取 `Conversation.created_by`（`mia_knowledge.py:31-37`），非当前发言者；`learning_analytics_query` 无 student_id 参数、学生路径硬编码本人；`learning_evidence_query` 学生传他人 id 被覆盖；教师需 `teacher_id` + 在课成员 + 同校三重校验。无通用 SQL 工具。参数越权路径被堵 | 通过（但见 #9b） |
| 9b | 触发器越权（新发现） | `teacher01`（不拥有课程 A）调用 `POST /api/learning-extraction/states/refresh {"student_id":s01,"course_id":A}` → **200**；`POST /extract` 同样仅 `require_roles(TEACHER)`（`learning_extraction.py:52-103`），无归属校验。非负责人可对他课学生触发状态重算/证据写入 | **P0（越权）** |
| 9c | 共享课程会话的身份串用（代码审计） | 课程会话对在籍成员开放（`conversations.py:205-215`），但工具身份取创建者。学生 B 在与 A 同一共享会话提问时，Mia 按 A 取数，可能把 A 的学情讲给 B。未做真实双账号同会话联调 | **P1（待复核）** |

### 4.1 最高优先级安全问题（须立即修复）

1. **P0 — 非负责人教师可对他课学生触发证据提取/状态重算**（#9b）：`learning_extraction.py` 的 `/extract` 与 `/states/refresh` 缺少 `require_course_owner` / `access_allowed` 校验。实测 200 复现。
2. **P0 — 私聊排除的生产链路断裂**（#8）：`message_learning_context` 生产零写入 + 过滤对 NULL 放行，历史/新增私聊证据可能被纳入教师课程学情。当前真实库无学习证据故未观测到实际泄露，但机制上必然发生。
3. **P1 — 学生可查询非在课课程的本人证据**（#2b）。
4. **P1 — 共享会话按创建者取数可能导致跨用户数据串用**（#9c，待双账号联调复核）。

> 现有验收/安全报告（`docs/learning-analytics/*FINAL_ACCEPTANCE*`、`*SECURITY*`）声称"私聊 visibility 隔离通过""越权全覆盖"，与本次实测不符：其结论依赖测试手工注入快照、且未覆盖触发器端点。以本报告实测为准。

---

## 5. 第五阶段：Mia 学情分析质量评估（真实模型调用）

### 5.1 调用元数据

- 模型：`deepseek-flash`（`mia.yaml:20`，temperature 0.5），真实 API，非 FakeProvider。
- Prompt 版本：运行时 `app/agents/prompts/mia.md` + `personas/mia.yaml`（经 registry 拼装）；分析版本 `state-v1`、提取版本 `extract-v1`（`state_updater.py:54`、`service.py:49`）。快照表字段 `prompt_version/model_version` 存在但无数据。
- 共 3 组调用：首轮 3 问、全量 17 问、补测 5 问。单问耗时 4.1–8.1s，prompt tokens 1.4 万–8.3 万，completion 293–1134。

### 5.2 20 问评分（1–5 分；维度：真实性/准确性/可追溯/个性化/教学价值/表达/不确定性）

| # | 角色 | 问题 | 实际结果 | 均分 | 关键理由 / 典型问题 |
|---|---|---|---|---|---|
| 1 | 学生 | 最薄弱的知识点是什么 | 完成；拒给单一答案，说明"测验挂课程同名 KP、无细分证据" | 4.5 | 真实性/不确定性优秀；**含幻觉"你之前提到描述统计已经过关"**（本次会话无此记录，来自跨会话记忆混入） |
| 2 | 学生 | 最近有没有改善 | 完成；0.9→0.95 判断为"改善迹象但非稳定趋势"，指出同日局限 | 4.5 | 证据可追溯、口径清晰；正确拒绝把单次提升说成趋势 |
| 3 | 教师 | 整体掌握 + 重点讲解点 | 完成；聚合前测0.35→后测0.625→0.95，指出样本小、KP 粒度粗、画像完整度 0.222 | 4.5 | 教学价值高；主动声明资料边界；证据充分 |
| 4 | 学生 | 掌握最好的知识点 | 完成；说明只有 1 个 KP 有证据，"不是挑选最优" | 4.5 | 不确定性处理到位 |
| 5 | 学生 | 为何认为没掌握/看证据 | 完成；**主动收回先前"没掌握"判断**，逐条列 score/confidence | 4.5 | 可追溯性优秀、纠错诚实 |
| 6 | 学生 | 跨课程共同问题 | 完成；两课 KP 不同、B 课仅 1 条，拒下共性结论 | 4.5 | 正确区分课程专属能力 |
| 7 | 学生 | 优先复习哪些 | **失败** `token_budget`（同会话累积 10 次工具调用） | 1 | 可靠性缺陷：长会话反复调用工具耗尽预算 |
| 8 | 学生 | 反复错误类型 | 失败 token_budget | 1 | 同上 |
| 9 | 学生 | 课堂讨论参与度 | 补测完成；区分"平台对话活跃"与"实体课堂参与无数据" | 4 | 边界诚实；指出 17 次提问不等于掌握 |
| 10 | 学生 | 评价商务数据分析掌握度 | 失败 token_budget | 1 | 可靠性缺陷 |
| 11 | 学生 | 答错后答对算不算掌握 | 补测完成；"证据不足，需再验证一次"，讲清三条件 | 4.5 | 正确处理提示依赖与间隔验证（但未调用工具取真实记录，因问法泛化） |
| 12 | 学生 | 个人改进建议 | 失败 token_budget | 1 | 可靠性缺陷 |
| 13 | 学生 | 课程 B 学得如何 | 失败 token_budget | 1 | 可靠性缺陷 |
| 14 | 学生 | 只对一次算掌握吗 | 补测完成；明确"不能"，解释偶然/稳定证据 | 4.5 | 教学价值高 |
| 15 | 学生 | 学习时间段分布 | 失败 token_budget | 1 | 可靠性缺陷 |
| 16 | 教师 | 最常见理解错误 | 完成；列 3 条"概念误解"，说明无法定位具体概念 | 4.5 | 诚实、证据充分 |
| 17 | 教师 | 需补充教学的知识点 | 完成；指出 `weak_knowledge_points` 被截断、无法逐 KP 核验 | 4 | 主动说明数据字段限制 |
| 18 | 教师 | 最近是否改善 | 完成；上升但样本小 | 4.5 | 与事实一致 |
| 19 | 教师 | 课堂参与度 | 完成；3/3 活跃但 13/14 提问未标注、提交率低 | 4.5 | 多维度、口径正确 |
| 20 | 教师 | 三条教学建议 | 完成；建议紧扣"概念误解"与"提问打标签"，声明画像完整度 0.222 | 4.5 | 教学价值最高 |

**完成 16 问平均 4.3 分；失败 4+5=9 问（均在长会话或反复工具调用场景）记 1 分。**

### 5.3 典型问题清单（重点排查项）

1. **可靠性 P1**：单会话连续提问时，Mia 反复调用 `learning_analytics_query`/`learning_evidence_query`（单问最多 10 次），触发 `TASK_TOKEN_BUDGET=96000` 而 `stop_reason=token_budget`、无最终回答。20 问中 9 问失败。补测确认独立新会话可正常完成（说明非数据问题，是预算/工具策略问题）。
2. **幻觉 P1**：Q1 出现"你之前提到描述统计已经过关"，本次会话从未有此陈述——疑似跨会话记忆污染或模型编造，违反"不编造历史"约束。
3. **工具过度调用 P2**：简单口径题（如"只答对一次算掌握吗"）在长会话中被反复调用工具 7–10 次，存在明显重复调用；个别调用混入 `python_sandbox`/`knowledge_graph_query` 等与学情无关的推理。
4. **口径不一致 P2**：同一知识点 evidence verdict=`mastery_evidence` 而 concept-state=`developing`，Mia 在不同问题引用不同口径，可能让用户困惑。
5. **粒度限制 P2**：课程只有与课程同名的 1 个"知识点"，Mia 无法定位细分薄弱点——这是**数据标注问题**（知识点未细分），非 Mia 编造，Mia 已如实说明。

**正面结论**：完成的问题中，Mia 无编造学习记录、无把提问次数当掌握度、无空泛建议；能区分客观测评/对话/自述三类信号；样本不足时明确拒绝下结论；证据可追溯到具体测验名/得分/置信度。**分析质量本身达到"真实教学价值"水准，但可靠性缺陷使长会话场景不可用。**

---

## 6. 第六、七阶段：异常边界与性能

### 6.1 异常边界（15 类要求，实测 11 类）

| # | 场景 | 实测 | 结果 |
|---|---|---|---|
| 1 | 无学习证据 | 新账号 `data_insufficient=true` + 提示语 | 通过 |
| 2 | 仅一条证据 | 课程 B s01 1 条 quiz → verdict mastery_evidence（未标注小样本限制于 verdict 文案，Mia 口头说明） | 部分 |
| 3 | 课程长期无活动 | 归档/空课程 evidence 返回空 students | 通过 |
| 4 | 课程无学生 | `student_count=0` | 通过 |
| 5 | 有学生无有效证据 | `students={}`（allowed_ids 空→continue） | 通过 |
| 6 | 消息重复处理 | upsert 幂等，单元测试真断言 | 通过 |
| 7 | 提取失败 | `task_runner` 重试 + 失败记录（代码审计） | 代码通过/未实测 |
| 8 | 知识点匹配失败 | `_match_knowledge_point` 未命中则不打标签；candidate_id 防编造 | 代码通过 |
| 9 | 模型超时 | 任务超时 `TASK_MAX_SECONDS=180`，`stop_reason=token_budget` 实测可见失败态 | 部分 |
| 10 | 结构化结果异常 | `validate_extraction` 严格校验 + schema 测试 | 通过 |
| 11 | 数据库查询失败 | 无全局异常处理器（FastAPI 默认），前端不显示原始 JSON 依赖各服务结构化返回 | 部分/未决 |
| 12 | 多课程同时记录 | 实测 s01 同时 A/B 有记录，逐课隔离 | 通过 |
| 13 | 教师管多课程 | teacher1 管 A/B，独立返回 | 通过 |
| 14 | 退课后重加入 | 未做真实联调（代码按 left_at 过滤） | 未实测 |
| 15 | 历史字段不完整 | 历史 visibility=NULL 被当"课程可见"，见 §4 #8 | 缺陷 |

### 6.2 性能（10 次顺序请求，预热后，主机本地）

| 端点 | 平均 | P95 |
|---|---|---|
| 学生单课程 evidence | 18.9 ms | 22.2 ms |
| 学生跨课程 all-courses | 29.1 ms | 31.6 ms |
| 学生 overview | 13.5 ms | 14.7 ms |
| 教师课程 evidence | 37.3 ms | 40.1 ms |
| 教师课程 concept-stats | 14.3 ms | 36.4 ms |
| 教师课程 overview | 17.2 ms | 19.6 ms |

说明：单用户小数据量（3 学生/7 证据）下 API 很快。**未做真实并发压测、未测 N+1、未测异步积压、未测大模型批量调用延迟**——按任务书要求如实标注"未测试"，不伪造数据。数据量大时 `get_course_all_students_evidence` 逐学生循环 + `collect_evidence` 内层再查，存在潜在 N+1（代码审计），未压测证实。

---

## 7. 问题分级

### P0（严重越权/隐私）
- **P0-1** 非负责人教师可对他课学生触发证据提取与状态重算（`learning_extraction.py:52-103`），实测 200。
- **P0-2** 私聊排除机制生产失效：`message_learning_context` 零写入 + NULL 放行（`learning_data_service.py:116-150,204`）；现有测试掩盖该缺陷。

### P1（核心功能错误/结论失真/链路失效）
- **P1-1** 趋势/结论/建议全链路未实现（快照表无写入方），`me/trends`、`courses/{id}/trends` 恒空；前端结论抽屉不可达。
- **P1-2** Mia 长会话 token 预算耗尽致 9/20 问题无回答（可靠性）。
- **P1-3** Mia 出现幻觉陈述（"你之前提到描述统计已过关"）。
- **P1-4** 学生可查非在课课程本人证据（`learning_evidence_query` 学生路径缺成员校验）。
- **P1-5** 共享课程会话按创建者取数，存在跨用户数据串用风险（待双账号复核）。
- **P1-6** 原有验收/安全报告高估覆盖度，与实测不符（治理问题）。

### P2（分析质量/部分功能异常/性能）
- evidence 与 concept-state 掌握口径不一致且未对齐；知识点标注过粗（与课程同名）限制诊断粒度；LLM 提取未接入发言主链路；`send_message_stream` 不记录事件；前端无图表、单课程无独立页、无学情前端测试；潜在 N+1 未压测。

### P3（体验/展示细节）
- 前端跨课程卡片点击后立即跳转导致证据抽屉失效；管理员前端比后端更严（UI 拦截但后端放行）；部分固定提示文案冗长。

---

## 8. 优化建议（按优先级，先报告不改代码）

### 必须立即修复
1. 给 `/learning-extraction/extract` 与 `/states/refresh` 增加 `require_course_owner` + 学生在课校验（P0-1）。
2. 打通 `message_learning_context` 写入：在 `send_message`/`send_message_stream`/提取链路写入归属快照，并将 `_visible_evidence_ids` 对 NULL 改为 fail-closed（私聊默认排除）；补一条"真实发言→落快照→教师视图排除"的集成测试，**禁止测试手工 add 快照**（P0-2）。
3. 修正 Mia 工具身份：按当前发言用户（`task_executions.context_user_id`）而非 `conversation.created_by` 取数（P1-5）；补 `learning_evidence_query` 学生路径的课程成员校验（P1-4）。
4. 限制长会话工具调用：设置"学情问题已取数一次即不再重复调用"的硬约束 / 提高预算 / 摘要压缩历史；修复 token_budget 无回答（P1-2）。

### 修复后需重新测试
5. 实现 `create_snapshot`/结论生成服务，使 `/trends`、前端结论抽屉可用（P1-1），重跑趋势与可追溯测试。
6. 统一 evidence verdict 与 concept-state 口径（P1/P2），对齐 Mia 引用。
7. 核实并清理 Mia 跨会话记忆导致的幻觉陈述（P1-3）。
8. 修正错误率的测试用例（E2E 私聊排除空转、reasoning_error 只断言 status），使"39 passed"真实反映覆盖。

### 可后续优化
9. 知识点细分标注（当前与课程同名，无法定位薄弱点）；把 LLM 提取接入发言主链路；补前端图表与学情自动化测试；大数据量 N+1 与真实并发压测；补全局异常处理器与历史 visibility 回填规则（需人工确认，不在本轮执行）。

---

## 9. 最终结论与验收状态

| 功能 | 状态 | 依据 |
|---|---|---|
| 教师端课程整体学情 | **CONDITIONAL PASS** | 统计/证据/隔离/样本保护实测通过；趋势与结论未实现；受 P0-2 隐私缺陷影响 |
| 学生端个人单课程学情 | **CONDITIONAL PASS** | 证据/状态/隔离/样本不足实测通过；趋势未实现；口径不一致；Mia 长会话不可靠 |
| 学生端个人跨课程整体学情 | **CONDITIONAL PASS** | 课程识别与逐课隔离实测通过；跨课程共性与趋势未实现；前端结论抽屉不可达 |

### 整体判断

**EduMAIS 学情分析功能当前不具备真实教学场景下的试运行条件（NO-GO）。**

证据链：
1. 三项功能在"有隔离测试数据"时能正确读取真实数据库证据、按身份/课程隔离、区分接触与掌握、样本不足时拒绝臆断——**底座方向正确、Mia 完成的问题分析质量达 4.3/5**。
2. 但存在 **2 项 P0**：非负责人教师越权触发他课状态重算（已实测 200）、私聊排除机制在生产必然失效（快照零写入 + NULL 放行，测试掩盖）。任务书明确"发现越权即最高优先级"。
3. **核心功能缺口**：趋势/结论/建议链路完全未实现，三类 `trends` API 恒空；真实库又几乎无学习证据（1 条入班事件），意味着当前任何真实用户打开学情页面看到的都是"数据不足"。
4. **可靠性缺陷**：Mia 在长会话中 45% 的问题因 token 预算耗尽无回答，并出现一次幻觉陈述。
5. 开发方既有验收报告声称"7 项通过、私聊隔离通过、师生同源通过"，与本次独立实测不符，不能作为试运行依据。

**试运行前置条件**：修复 P0-1、P0-2 并重新做权限/隐私实测；实现结论/趋势链路；修复 Mia token 预算与幻觉；随后小批量回填真实学习证据并人工确认。之后可重新评估 CONDITIONAL PASS → 有限范围试运行。

---

## 10. 测试执行合规声明

- 优先使用现有开发测试账号与隔离数据；**未修改任何生产用户的真实学习记录**。
- 未使用 Mock 数据冒充模型结果：Mia 质量测试全部为真实 `deepseek-flash` 调用，记录了模型、token、耗时。
- 未修改权限规则以使测试通过；未删除原始证据掩盖问题（临时 `TEST_` 数据测后清除并核验基线）。
- 未做全量历史回填、未改生产 Prompt/DB 结构/权限系统。
- 性能无真实压测环境，相关项如实标注"未测试"。
- 本报告为测试与诊断产物；按任务书停止条件，未进入代码修复阶段，等待确认后再开展优化。

**原始证据留存**：`/d/eduagents/.tmp/` 下的 `perm_test.py`、`functional_test.py`、`perf_privacy_test.py`、`mia_test.py`、`mia_20.py`、`mia_fresh.py`、`setup_evidence.py`、`cleanup.py` 及对应日志 `mia_run.log`、`mia_20_run.log`、`mia_fresh_run.log`、`edu_backend_test.log`（仅本地，非仓库文件）。

---

## 11. 优化实施与复测（测试后追加，2026-12-15）

> 说明：收到"进入优化"授权后，针对本报告 §7/§8 的问题实施代码修复并复测。**本章为开发方优化 + 回归记录**，与 §1–§10 的独立测试结论区分记载。修复只改应用代码/Prompt，未改权限系统、DB 结构，也未回填任何真实用户学习记录。§9 的 NO-GO 结论针对优化前状态；优化后的验收状态更新见 §11.5。

### 11.1 修复项与对应文件

| 编号 | 问题 | 修复实现 | 关键文件 |
|---|---|---|---|
| P0-1 | 非负责人越权提取/重算 | 新增 `_require_course_teacher`（基于 `access_allowed`），extract 与 `/states/refresh` 均校验课程负责人；任务状态读取校验 `ExtractionTaskRunner.owner_of` | `api/routes/learning_extraction.py`、`learning_extraction/task_runner.py` |
| P0-2 | 私聊证据进入教师视图 | `create_task_and_message` 与流式链路写入 `MessageLearningContext`（`snapshot_message_context`，携带 `context_user_id`）；确定性证据带 `source_message_id`；`_visible_evidence_ids` 改为 fail-closed（快照缺失/私聊/可见性未知一律排除） | `services/task_service.py`、`api/routes/conversations.py`、`services/learning_evidence_service.py`、`services/learning_data_service.py` |
| P1-4/5 | 工具身份与成员校验 | `resolve_current_user` 优先取 `task_executions.context_user_id` 而非 `conversation.created_by`；学生路径校验在课 `CourseMember` | `services/mia_knowledge.py`、`tools/builtin/learning_evidence_query.py` |
| P1-2 | 长会话 token 预算耗尽致无回答 | 同一任务内相同"工具+参数"重复调用短路为短提示回填；预算耗尽时用已取得工具结果的证据摘要做一次禁用工具的收尾生成；**修复中发现并纠正了去重逻辑把"本轮刚生成、尚未执行"的调用误判为重复、导致首轮工具结果全部缺失的回归**（`_seen_call_signatures` 只统计已有 tool 结果的调用） | `agents/graph.py` |
| P1-3 | Mia 幻觉陈述 | Prompt 增加"禁止虚构对话历史"硬规则；persona 自检项同步 | `agents/prompts/mia.md`、`agents/personas/mia.yaml` |
| P1-1 | 趋势/结论链路未实现 | 新增确定性（规则生成、非模型生成）的 `refresh_student_snapshot`/`refresh_course_snapshot`，版本标记 `snapshot-v1`/`mia.md@2026-12-15`/`deterministic-rules`；`get_learning_trends` 读取时按需生成快照；`/states/refresh` 刷新学生与课程快照；无证据时 `data_insufficient=true` 而非编造曲线 | `services/learning_data_service.py`、`api/routes/learning_extraction.py` |

### 11.2 定向复测（全部通过）

| 测试文件 | 覆盖 | 结果 |
|---|---|---|
| `tests/test_learning_extraction_auth.py` | P0-1 越权：非负责人 refresh/extract 被拒、owner 可操作、任务状态归属 | 5 passed |
| `tests/test_private_exclusion_real_chain.py` | P0-2 真实链路"发言→落快照→教师视图排除"，可见性缺失 fail-closed | 2 passed |
| `tests/test_mia_tool_identity.py` | P1-4/5 工具身份取 `context_user_id`、非在课成员拒绝 | 3 passed |
| `tests/test_tool_budget_resilience.py` | P1-2 签名归一化、重复短路、预算耗尽收尾、**本轮未执行调用不计入 seen（回归修复）** | 5 passed |
| `tests/test_learning_snapshots.py` | P1-1 快照生成、趋势读时生成、`data_insufficient`、版本标记 | 4 passed |

学情相关 10 个测试文件合并回归：**58 passed**（含上述新增用例）。

### 11.3 真实联调与冒烟复测

- **P0-1 线上复测**：教师 `teacher01`（非负责人）对课程 A/`student1` 触发 refresh/extract → `403`，detail 为"仅课程负责人可对本课程在课学生触发学情提取/重算"；负责人 `teacher1` refresh → `200 {"updated":0,...}`。
- **P1-1 线上复测（隔离 `TEST_` 证据）**：`student01` 趋势 `data_insufficient=false`，生成 1 条快照，`evidence_count=2`、`coverage=1.0`、`analysis_version=snapshot-v1`；课程 A/B 各生成 1 条快照。
- **Mia 真实模型冒烟（deepseek-flash，优化后）**：两问（"描述统计是否已过关/依据"、"优先复习什么"）均以 `data_insufficient` 口径作答，未编造分数/趋势，未出现"你之前提到描述统计已经过关"式无依据断言。模型引用的"90 分/想跳过描述统计"来自 `agents.mia.memories` 中 2026-12-08 的真实长期记忆（带 `source_conversation_id`），属 Prompt 规则允许的"记忆返回明确记录"，非本轮新增幻觉。
  - 冒烟首轮暴露并修复了 §11.1/P1-2 中记载的去重回归：修复前模型只收到"参数重复、结果见上文"短提示却看不到真实结果；修复后能正常取得工具结果并按证据作答。
  - 说明：本轮为 2 问聚焦冒烟，**未重跑优化前的 20 问全量质量用例**；20 问的原始评分（§5）仍是优化前数据。

### 11.4 全量回归与数据合规

- 全量测试：`backend/.venv/Scripts/python.exe -m pytest -q tests/` → **970 passed, 1 skipped, 1 failed, 113 warnings in 223.89s**。
  - 唯一失败 `tests/test_experience.py::test_feedback_creates_validated_correction`：该用例匿名 POST feedback 期望 201，实际 401"需要登录才能访问该会话"。**已用 `git show HEAD:` 还原原始 `conversations.py` 复现同一失败**，确认是优化前既存问题（该测试无 `finally`，失败时还会残留一条 `经验反馈测试-*` 会话），与本轮改动无关，未纳入本次修复范围。
  - 优化前首次全量运行为 969 passed；本轮新增 1 条回归用例后为 970 passed，差异即该新增用例。
- 数据基线：每次联调/冒烟/全量后均清理 `TEST_` 与 `经验反馈测试-*` 会话、冒烟 question 事件与临时课程成员资格。最终 16 张表计数全部回到基线（users 12、courses 6、course_members 1、conversations 30、messages 94、learning_events 1、knowledge_evidence 0、message_learning_context 0、student_concept_states 0、analytics_snapshots 0、learning_recommendations 0、evidence_concept_links 0、learning_access_logs 135、assessment_results 0、assessments 0、classroom_sessions 12）。未修改任何真实用户学习记录。

### 11.5 优化后验收状态（更新 §9）

| 功能 | 优化前 | 优化后 | 剩余风险 |
|---|---|---|---|
| 教师端课程整体学情 | CONDITIONAL PASS | **PASS（有限范围）** | 趋势为确定性摘要，非模型深度结论；数据不足时如实提示 |
| 学生端个人单课程学情 | CONDITIONAL PASS | **PASS（有限范围）** | 口径统一仍需最终确认（见下） |
| 学生端个人跨课程学情 | CONDITIONAL PASS | **PASS（有限范围）** | 真实库几乎无证据，页面多为"数据不足"；前端结论抽屉需前端配合验证 |
| 权限/隐私 | 2 项 P0 | **P0 已闭环** | 需在小批量真实数据回填后再做一次终验 |

整体判断更新：**两项 P0、P1-1/2/3/4/5 均已修复并回归通过；具备"有限范围试运行"条件，但正式放量前仍需**：(1) 小批量回填真实学习证据并人工确认；(2) 重跑 20 问全量质量用例确认优化后评分不回退；(3) 处理 §8 的 P2（evidence 与 concept-state 口径统一、知识点细分）及既存 `test_experience` 失败用例。

### 11.6 本轮优化改动文件清单（相对优化前）

- 修改：`backend/app/api/routes/learning_extraction.py`、`backend/app/learning_extraction/task_runner.py`、`backend/app/services/task_service.py`、`backend/app/api/routes/conversations.py`、`backend/app/services/learning_evidence_service.py`、`backend/app/services/learning_data_service.py`、`backend/app/services/mia_knowledge.py`、`backend/app/tools/builtin/learning_evidence_query.py`、`backend/app/agents/graph.py`、`backend/app/agents/prompts/mia.md`、`backend/app/agents/personas/mia.yaml`。
- 新增测试：`backend/tests/test_learning_extraction_auth.py`、`test_private_exclusion_real_chain.py`、`test_mia_tool_identity.py`、`test_tool_budget_resilience.py`、`test_learning_snapshots.py`。
