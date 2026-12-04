# AGENT_INTELLIGENCE_AUDIT — EduMAIS 全系统 Agent 能力专项审计

> 审计时间：2026-12-04
> 审计对象：`d:\eduagents\multi-agent-classroom`（commit `ded410f`）
> 审计方式：逐文件阅读真实代码 + 运行现有测试 + 用项目真实解析器解析已上传培养方案
> 本轮约束：不修改任何业务代码；不以 TODO/注释/规划代替实现；不虚构测试结果

---

## 0. 审计环境与可复现命令

| 项 | 真实情况 |
|---|---|
| 代码版本 | `ded410f feat: 完成 PPT 实时协同、平台图标与多角色教学演示能力` |
| 后端 | FastAPI + SQLAlchemy 2.x(async) + LangGraph + LangChain |
| 数据库 | 生产/开发目标为 PostgreSQL 16（`backend/.env`），本次审计时本机 Docker/PostgreSQL **未运行**，业务库真实状态无法读取（见 §8 待验证） |
| 测试运行 | `cd backend; .\.venv\Scripts\python.exe -m pytest tests -q`（Python 3.14.0） |
| 真实数据 | 已上传培养方案 `backend/data/uploads/curriculum/c2729586-.../efb84300c8ff479f9700987b8daac91e.pdf`（2,313,328 字节，与仓库根目录《经济学（智能商务）2024版本科培养方案20240627（定稿）.pdf》同尺寸） |

真实解析命令（可直接复现）：

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from app.services.curriculum_parser import parse_curriculum_file; p=parse_curriculum_file(open(r'data/uploads/curriculum/c2729586-90b8-49c4-a57a-e0ae73649f60/c61b0257-3288-4222-9f5e-7a96221b45c9/efb84300c8ff479f9700987b8daac91e.pdf','rb').read(),'curriculum.pdf'); print(len(p.courses), p.total_credits, p.major_name)"
```

真实输出：`73 175 经济学（智能商务）`。

---

## 1. 真实系统架构

### 1.1 分层结构（以代码为准）

```
前端 React + TS + Vite
  pages/ClassroomSessionPage.tsx、DiscussionsPage.tsx、KnowledgeCenterPage.tsx
  services/api.ts + SSE EventSource（按 event_id 去重、Last-Event-ID 补拉）
        │ REST + SSE
后端 FastAPI（单进程 asyncio）
  api/routes/conversations.py  发问入口
  services/task_service.py     任务编排（单 Agent / 多 Agent 分流）
  services/classroom_context.py 课件页上下文快照
  services/design_context.py    课程设计上下文
  agents/discussion.py          DiscussionRunner + LangGraph 父图（多 Agent）
  agents/executor.py + agents/graph.py  单 Agent LangGraph 子图（generate ↔ tools）
  agents/registry.py + agents/config.py + personas/*.yaml + prompts/*.md
  messaging/bus.py             MessageBus（messages 表 + 事件）
  tools/registry.py → tools/executor.py → tools/builtin/*
  skills/registry.py → skills/loader.py → skills/executor.py
  memory/manager.py（Store 长期记忆）+ memory/experience.py（经验库）
  memory/runtime.py（AsyncPostgresSaver / AsyncPostgresStore）
  events/broker.py（task_events + 进程内/Redis 广播）+ SSE
  models/*（SQLAlchemy）+ alembic/versions/*
```

### 1.2 一次提问的真实链路

1. `POST /api/conversations/{id}/messages` → `api/routes/conversations.py` 校验会话与课程成员身份。
2. `task_service.create_task_and_message()` 写 user `Message` 与 `TaskExecution`（`services/task_service.py:44-79`）。
3. `run_task()` 读取会话、参与者、全部历史消息；如绑定课堂则构建 `ClassroomContext` 快照并持久化到 `task_executions.classroom_context`（`task_service.py:116-170`）。
4. 单参与者 → `AgentExecutor.run()`；多参与者 → `DiscussionRunner.run()`（`task_service.py:194-237`）。
5. `DiscussionRunner` 父图只有两个节点：`dispatch` 与 `agent_turn`（`agents/discussion.py:589-594`）。
6. `dispatch` 每次都用 `pick_opening()` 选首位发言者（`discussion.py:596-609`），随后 `next_agent()` 按「发言次数最少 + 参与者顺序」轮转（`discussion.py:297-312`）。
7. `agent_turn` 为当前 Agent 组装 `system = 完整 Solo Prompt + Skill 候选 + 记忆 + 经验 + 协作协议`，`user = 当前问题 + 最近 8 条公开消息 + 分工/分歧提示`（`discussion.py:315-436`）。
8. 模型原生 Tool Calling 循环最多 4 轮（`discussion.py:686-808`），工具经 `ToolExecutor` 做权限、Schema、超时、日志（`tools/executor.py`）。
9. 解析 JSON 决策 `RESPOND/ASK_USER/MESSAGE_AGENT/REQUEST_HELP/CHALLENGE/USE_TOOL/WAIT/FINISH`（`discussion.py:169-227`），落库并广播 SSE。
10. 结束后异步提取长期记忆与经验（`task_service.py:530-555`）。

### 1.3 三个 Agent 的真实加载方式

- 固定 ID：`FIXED_AGENT_IDS = ("alex", "mia", "ethan")`（`agents/config.py:13`），身份证校验拒绝任何第四个 Agent（`config.py:149-154`）。
- `AgentRegistry.load()` 读取 `personas/{id}.yaml` + `prompts/{id}.md` + `prompts/_protocol.md`，展开 `skill_packs`，并校验「Skill 必须授权给本 Agent」「工具偏好必须属于真实 tool_permissions」（`registry.py:32-70`，`config.py:129-140`）。
- 每个 Agent 的 System Prompt = 独立人格 Prompt + 能力画像 + Skill 清单 + 行为策略 + 课堂协议 + 身份确认（`registry.py:71-146`）。
- 模型参数真实生效：Alex `temperature 0.35 / max_output 1400`；Mia `0.5 / 1000`；Ethan `0.75 / 900`（`personas/*.yaml`）。

---

## 2. 已实现 / 部分实现 / 未实现清单

### 2.1 Agent 基础架构

| 能力 | 状态 | 证据 |
|---|---|---|
| 固定三 Agent 定义与注册 | 已实现 | `agents/config.py:13,149`；`agents/registry.py:32-70` |
| 独立 Prompt / 人格 / 能力画像 | 已实现 | `agents/registry.py:71-146`；`personas/*.yaml` |
| 模型、温度、输出上限 | 已实现 | `agents/config.py:104-108`；`discussion.py:626-630` |
| Skill / Tool 差异化授权 | 已实现 | `tools/permissions.py`；`registry.py:59-61` |
| Agent 私有长期记忆 | 部分实现 | 仅按 `agent_id` 隔离（`memory/manager.py:37-40`），**无用户/课程维度** |
| Agent 上下文构造 | 部分实现 | 三 Agent 共用同一套问题+转录模板（`discussion.py:412-436`），无差异化课程上下文 |
| Agent 间消息传递 | 已实现 | `messaging/bus.py`；`discussion.py:463-517` |
| 多 Agent 执行顺序 | 部分实现 | 有动态 WAIT/FINISH，但首轮固定 `pick_opening`、后续按次数轮转（`discussion.py:230-241,297-312`） |
| 教学策略规划 | 未实现 | 全仓库无 TeachingPlan / Planner 实体 |
| 教学质量检查 | 未实现 | 无质量检查节点；`SkillEvaluator` 只校验 Skill 输出字段 |

### 2.2 Harness 与 LangGraph

| 能力 | 状态 | 证据 |
|---|---|---|
| LangGraph 状态与节点 | 已实现 | `agents/discussion.py:93-112,589-594`；`agents/graph.py:369-379` |
| DiscussionRunner / 调度 | 已实现 | `discussion.py:244-312` |
| 轮次与预算控制 | 已实现 | `discussion.py:282-296`；`core/budget.py` |
| Message Bus | 已实现 | `messaging/bus.py` |
| Checkpointer / Store | 已实现（依赖 Postgres） | `memory/runtime.py:35-55`；SQLite 模式下自动禁用 |
| SSE 事件流 | 已实现 | `events/broker.py`；`api/routes/conversations.py` |
| 工具调用过程 | 已实现（原生 + DSML 兼容） | `discussion.py:686-808`；`model/dsml.py` |
| 异常与断点恢复 | 已实现 | `task_service.py:90-109,116-170`；`memory/runtime.py` |
| 动态选择 Agent | 部分实现 | 仅在转录中让模型自行 WAIT/FINISH，调度器本身不根据任务类型选人 |
| 有条件参与 | 部分实现 | 依赖模型输出 WAIT，非教学计划判定 |
| 同轮共享一致上下文 | 部分实现 | 共享「最近 8 条公开消息」，无课程/知识点/学情快照 |
| 不同 Agent 读取不同上下文 | 未实现 | `_request_messages()` 对三 Agent 完全同构 |

### 2.3 课程与培养方案体系

| 能力 | 状态 | 证据 |
|---|---|---|
| 学校 / 学院 / 专业 | 已实现 | `models/organization.py` |
| 培养方案版本 | 已实现 | `models/curriculum.py:28-74` |
| 培养方案 PDF/DOCX/XLSX 解析 | 已实现 | `services/curriculum_parser.py` |
| 课程实体 / 审核状态 / 溯源 | 已实现 | `models/curriculum.py:77-107` |
| 课程级先修关系 | 已实现 | `models/curriculum.py:110-131` |
| 知识来源 / 章节 / 知识点 / 关系 / 切片 | 已实现 | `models/knowledge.py` |
| 课程画像 CourseProfile | **未实现** | 无模型、无服务、无接口 |
| 知识点级先修关系 | 部分实现 | 表结构支持 `KnowledgeLink.relation_type`，但导入只写课程级 `prerequisite`（`services/knowledge_service.py:504-547`） |
| 跨课程知识关联 | 部分实现 | 仅管理员手工建立候选关系（`knowledge_service.py:655-691`），无自动/半自动提取 |
| 关系审核机制 | 已实现 | `knowledge_service.py:694-739` |

### 2.4 学情与上下文

| 能力 | 状态 | 证据 |
|---|---|---|
| 学习事件 / 测评 / 访问审计 | 已实现 | `models/learning.py` |
| 个人 / 班级学情统计 | 已实现（确定性统计） | `services/learning_service.py:333-526` |
| 学生课程关系与权限 | 已实现 | `models/course.py`；`api/routes/learning.py` |
| 智播课堂与 PPT 上下文 | 已实现 | `services/classroom_context.py:152-269` |
| 当前 AgentContext | 未实现 | `core/agent_context.py` 仅是工具运行时 contextvar（conversation_id/task_id/agent_id），不是教学上下文 |
| 知识点掌握证据 | 部分实现 | 仅提问事件 + 测评分数，无「证据来源 + 置信度」模型 |
| 先修知识诊断 | 未实现 | 无任何诊断服务或工具 |
| 课堂提问的知识点自动标注 | 部分实现且存在缺陷 | `learning_service.py:115-139` 只用 `KnowledgePoint.course_id` 匹配，而培养方案导入的知识点只写 `curriculum_course_id`（`knowledge_service.py:476-489`），**导致导入知识点无法被标注** |

### 2.5 Tools 与 Skills

| 能力 | 状态 | 证据 |
|---|---|---|
| 工具注册 / 权限 / 执行 / 日志 | 已实现 | `tools/registry.py:112-138`；`tools/executor.py` |
| 知识检索（本地文档） | 已实现 | `tools/builtin/knowledge_retrieval.py` |
| 专业知识检索（培养方案/资料） | 已实现 | `tools/builtin/major_knowledge_search.py` |
| 学情统计查询 | 已实现 | `tools/builtin/learning_analytics.py` |
| 统计分析 / 图表 / Python 沙箱 | 已实现 | `statistics_tool.py`、`data_visualization.py`、`python_sandbox.py` |
| Skill 三层加载 + 工具证据 | 已实现 | `skills/registry.py`、`skills/executor.py` |
| 课程画像查询工具 | 未实现 | — |
| 先修关系查询工具 | 未实现 | Mia 只能通过检索结果间接看到 `related_points`（`mia_knowledge.py:compact_hit`） |
| 学生知识掌握证据工具 | 未实现 | 只有聚合统计，无知识点级证据查询 |
| 例题 / 练习题生成 | 未实现 | — |
| 公式与计算校验 | 部分实现 | `calculator` + `python_sandbox`，无符号推导/公式等价校验 |
| 答案质量检查 | 未实现 | — |

### 2.6 记忆与持续进化

| 能力 | 状态 | 证据 |
|---|---|---|
| 会话记忆 / 断点恢复 | 已实现 | Checkpointer（`memory/runtime.py`） |
| Agent 私有长期记忆 | 部分实现 | `memory/manager.py`，namespace 只含 agent_id |
| 经验库（候选/验证/检索） | 已实现 | `memory/experience.py:81-310` |
| 学生个体记忆 | 未实现 | 记忆键无 student_id |
| 课程知识记忆 | 部分实现 | 由 `knowledge_points/chunks` 承担，非「记忆」层 |
| 教学经验库（课程/知识点维度） | 未实现 | `agent_experiences` 无 course_id / knowledge_point_id / 推荐策略 / 验证方法 |
| 测试评估记录 | 未实现 | 无评测表、无 rubric、无失败归因表 |

### 2.7 测试与质量评价

| 能力 | 状态 | 证据 |
|---|---|---|
| 单元 / 接口测试 | 已实现 | `backend/tests` 共 24 个测试文件、240 个 test 函数 |
| Mock 模型测试 | 已实现 | `tests/test_discussion.py`、`tests/test_capability.py` 等用 fake provider |
| 真实模型集成测试 | 未实现 | 测试中没有真实 API Key 调用用例 |
| 前端渲染测试 | 未实现 | 无 Playwright/Vitest 用例 |
| Agent 教学质量评价 | 未实现 | 无 rubric、无独立评分模型、无回归基线 |
| 测试集（60 条） | 未实现 | 无结构化 case 文件 |

---

## 3. 最严重的五个问题

### 问题 1：调度器没有「教学决策」，三 Agent 事实上仍会轮转出场

- 现象：`dispatch` 固定用 `pick_opening()` 选第一位（`discussion.py:596-609`），之后 `next_agent()` 用「发言最少优先」轮转（`discussion.py:297-312`）。
- 影响：只要模型不主动 WAIT/FINISH，一轮内 Alex、Mia、Ethan 都会发言；无法表达「这道概念题只需要 Alex」「Python 实操题跳过 Ethan」。
- 违反目标：第四轮「允许 Agent 不参与」「不要强制每轮三个 Agent 都发言」。

### 问题 2：没有任何课程/知识点/学情上下文进入讨论链路

- 现象：`DiscussionRunner` 只接收 `question`、`participants`、`classroom_context_block`、`available_pages`（`discussion.py:250-279`）；`_request_messages()` 不含课程、培养方案、知识点、先修、学情（`discussion.py:412-436`）。
- 影响：Agent 无法知道「当前是《商务数据分析》第 3 章」「先修是概率论」「该生概率论测评 42 分」；Mia 的「课程连接者」定位只能靠模型自己调用检索工具碰运气。
- 违反目标：第三轮「教学上下文装配」、第四轮「基于 TeachingPlan 调度」。

### 问题 3：课程知识体系只有「课程级」，缺 CourseProfile 与知识点级先修

- 现象：`import_curriculum()` 为每门课建 1 个知识点、并用课程级先修生成 `prerequisite` 关系（`knowledge_service.py:468-547`）；`KnowledgePoint` 无课程画像字段；`KnowledgeLink` 虽支持任意 `relation_type`，但无知识点级提取流程。
- 影响：无法回答「学导数需要先掌握极限」「需求与需求量属于哪一章哪一节」；也无法做知识点级先修诊断。
- 真实数据佐证：该培养方案解析出 73 门课、31 门含先修，但先修仅到课程粒度，且存在可疑映射（如「宏观经济学 ← 城市与区域经济学 C」）。

### 问题 4：学情只有「行为统计」，没有「知识掌握证据」

- 现象：`learning_service.py` 明确只做事实统计，不计算掌握度（文件头注释 + `build_student_overview`）；`LearningEvent.knowledge_point_id` 只来自提问文本的字符串包含匹配（`learning_service.py:115-139`）。
- 影响：无法区分「修过课」「接触过知识点」「做对过题」「反复错」；Agent 只能拿到提问次数与测评总分。
- 附加缺陷：导入的培养方案知识点只写 `curriculum_course_id`，`_match_knowledge_point()` 按 `course_id` 查询，导致提问无法标注知识点（`learning_service.py:129-134` vs `knowledge_service.py:476-489`）。

### 问题 5：记忆与经验没有用户/课程边界，存在跨用户污染与隐私风险

- 现象：`memory_namespace(agent_id)` 只按 Agent 隔离（`memory/manager.py:37-40`）；`memory_manager.retrieve(agent_id, question)` 与 `experience_manager.retrieve(agent_id, question)` 均不接收 student_id/course_id（`discussion.py:631-634`）。
- 影响：学生 A 的学习偏好、困难点可能被注入学生 B 的对话；不同课程的经验会互相污染；与「学情严格隔离」的要求冲突。

---

## 4. 最值得复用的已有能力

| 复用对象 | 位置 | 复用方式 |
|---|---|---|
| 培养方案解析与审核链路 | `services/curriculum_parser.py`、`curriculum_service.py` | 直接作为课程知识底座，不重复建设 |
| 专业知识中心（来源/章节/知识点/关系/切片） | `models/knowledge.py`、`knowledge_service.py`、`knowledge_search.py` | 扩展 CourseProfile 与知识点级关系即可 |
| 权限化知识检索 | `services/knowledge_search.py:47-127`、`mia_knowledge.py` | 新增工具直接复用同一 scope |
| 学情确定性统计 | `services/learning_service.py` | 新增「掌握证据」时以事件为唯一事实源 |
| 课堂上下文快照 | `services/classroom_context.py` | 扩展为 TeachingContext 的 PPT 子块 |
| LangGraph 动态调度骨架 | `agents/discussion.py` | 在 `dispatch` 前插入 Planner，在 `agent_turn` 注入差异化上下文 |
| 工具/Skill 三层加载与证据校验 | `skills/registry.py`、`skills/executor.py` | 新增教学工具沿用同一权限与证据机制 |
| 经验候选→验证→检索 | `memory/experience.py` | 扩展为教学经验库（增加课程/知识点/策略字段） |
| 事件总线与 SSE | `events/broker.py` | 新增 `teaching_plan_ready` 等事件无需改协议 |

---

## 5. 真实数据验证：已上传培养方案

### 5.1 解析结果（真实运行）

| 指标 | 真实值 |
|---|---|
| 专业名称 | 经济学（智能商务） |
| 总学分 | 175 |
| 学制 | 4 年 |
| 学位 | 经济学学士 |
| 课程数 | 73 |
| 含先修课程的课程数 | 31 |
| 课程类别分布 | 专业选修 24、公共基础 18、专业必修 17、学科基础 9、实践 5 |
| 解析警告 | 0 条 |

### 5.2 发现的数据质量问题（必须在第三轮解决）

1. **先修关系可疑**：`宏观经济学 ← 城市与区域经济学 C`、`数据结构 ← 数字经济数据库原理` 等映射与课程常识不符，说明「先修课程」列按文本匹配存在误配；当前先修关系无审核状态字段（`CurriculumPrerequisite` 只有 `source/note`），无法标记「待核实」。
2. **知识点粒度过粗**：每门课只有 1 个知识点，名称 = 课程名；没有章节级知识点。
3. **知识点无法被学情匹配**：导入时未写 `KnowledgePoint.course_id`，导致 `learning_service` 的提问标注失效（见问题 4）。
4. **无课程画像**：课程只有名称、类别、学分、学时、学期、简介，没有课程定位、目标、重点难点、教学方式、实践程度、评价方式。
5. **无知识点级先修**：只有「课程 A 是课程 B 的先修」，没有「极限是导数的先修」。

---

## 6. 测试基线（真实执行）

- 测试文件：24 个；`test` 函数：240 个。
- 覆盖范围：Agent 配置、讨论调度、工具、Skill、知识中心、培养方案管理、学情、课堂、PPT、记忆、经验、用户体系。

### 6.1 可稳定执行的子集（真实结果）

```powershell
cd backend
$env:DATABASE_URL="sqlite+aiosqlite:///./data/test_baseline.db"
$env:CHECKPOINTER_BACKEND="sqlite"
.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_capability.py tests/test_discussion.py tests/test_memory.py tests/test_experience.py -q
```

真实输出：`2 failed, 35 passed, 19 warnings in 8.85s`。

失败项（**审计前已存在，本轮未修改任何代码**）：

```
FAILED tests/test_capability.py::test_capability_profiles_are_independent_and_auditable
  AssertionError: assert 'statistics' not in [... persona 中已包含 statistics ...]
FAILED tests/test_capability.py::test_participants_scope_is_isolated
  AssertionError: assert 'statistics' not in [...]
```

结论：这两条断言与当前 `personas/*.yaml` 的工具配置已经不一致（persona 已加入 `statistics` 等新工具），属于**测试滞后于配置**，不是运行时故障。

### 6.2 全量执行的阻塞（真实问题）

1. `tests/test_teacher_workspace.py` 文件头含 BOM（`U+FEFF`），Python 3.14 直接 `SyntaxError`，pytest 收集失败。
2. `scripts/test_personality.py` 同样含 BOM。
3. `scripts/test_tools.py` 与 `tests/test_tools.py` 同名，从 backend 根目录运行 pytest 会 `import file mismatch`。
4. 未安装 `pytest-timeout`，`--timeout` 参数不可用。
5. 部分测试进程在未配置 Postgres 时会长时间阻塞（`memory_runtime.start()` 尝试连接 `127.0.0.1:5432`），需用 `DATABASE_URL=sqlite...` + `CHECKPOINTER_BACKEND=sqlite` 运行。
6. 本轮尝试全量运行时，`tests/` 中部分文件（课堂/学情等组合）出现长时间无输出，已中止；**不将其记为通过**，列为待排查项。

### 6.3 环境结论

- 本机 Docker/PostgreSQL 未安装/未运行，因此无法执行依赖 PostgreSQL 的真实链路（Checkpointer/Store）。
- 所有「真实模型」测试均未执行（无调用），不做任何效果结论。

---

## 7. 推荐的开发优先级

1. **P0（第三轮）**：CourseProfile + 知识点级关系 + 掌握证据 + TeachingContext 装配 + 先修查询服务/工具 + 修复知识点匹配缺陷。
2. **P0（第四轮）**：Teaching Planner（规则优先、模型可选）+ `dispatch` 接入计划 + 三 Agent 差异化上下文注入 + 最终答案整合与质量检查。
3. **P1（第五轮）**：教学经验库（课程/知识点/策略维度）+ 记忆按 user/course 隔离 + 失败归因。
4. **P1（第六轮）**：60 条测试集 + 规则评价 + 独立模型评价 + 回归基线。
5. **P2（第七轮）**：端到端八场景验收 + 性能数据。

---

## 8. 待验证事项（信息不足，明确标注）

1. **业务库真实状态无法读取**：本机 Docker/PostgreSQL 未运行（`docker ps` 连接失败），无法确认线上库中培养方案版本是否 `published`、课程是否 `confirmed`、知识点是否 `approved`。本审计的课程数据结论来自「用项目真实解析器解析同一份上传原件」，不是数据库查询。
2. **真实模型端到端未执行**：本轮不调用 DeepSeek API，因此不对「回答质量」下结论；只在第六/七轮用真实 Harness 执行并记录。
3. **前端是否有隐藏的课程维度传参**：本次未逐页审查前端全部组件，只确认了 `pages/` 与 `services/api.ts` 的调用面；如后续发现前端已传课程 ID 而未被后端使用，需补充记录。

---

## 9. 本轮结论

EduMAIS 已经具备**真实可运行的多智能体协作骨架**（LangGraph + MessageBus + SSE + 工具/Skill/经验），以及**真实的培养方案与知识中心数据底座**；缺的不是「再加一个 Agent」，而是**把课程知识、学生证据和教学决策接进现有调度链路**。后续三轮应围绕「TeachingContext → TeachingPlan → 差异化 Agent 执行」这条主链改造，避免重写已稳定的执行器。
