# P5 阶段报告：研究方法、教学法、讨论协作与跨学科 Skills

日期：2026-11-23
范围：第五阶段（研究、教学、讨论和跨学科 Skills）

## 1. 阶段目标

在 P4 已建成的 Skill 包机制上，补齐研究、教学迁移、讨论协作与跨学科能力，并验证多 Skill 组合规划、多 Agent 讨论与工具证据链在真实模型任务中仍然成立。本阶段不新增 Tool，只新增领域 Skill 与配置，避免一次性扩大工具面。

## 2. 本阶段实现

### 2.1 新增 15 个 Skill（总数 34 → 49）

研究方法与学术实践（7，仅 Alex）：

| Skill | 分类 | 所需工具 | 核心产出 |
| --- | --- | --- | --- |
| `research_question_design` | research_question | 无 | 可回答的研究问题、范围、子问题、可行性 |
| `literature_review` | literature | `academic_search` | 检索策略、主题、共识、分歧、缺口、真实来源 |
| `research_method_selection` | research_method | 无 | 候选方法、选择标准、数据要求、取舍 |
| `research_design` | research_design | 无 | 设计类型、变量、抽样、流程、效度威胁、伦理 |
| `academic_writing` | writing | 无 | 提纲、论点、证据绑定、表达要求、检查清单 |
| `citation_management` | citation | `citation_verification` | 已核实/待核实/不匹配、格式规则 |
| `research_quality_review` | research_review | 无 | 设计与问题匹配度、效度问题、证据强度、可复现性 |

教学迁移与误区（2，仅 Mia）：

- `learning_transfer`：近迁移、远迁移、边界与练习。
- `misconception_detection`：具体误解、成因、纠正表述与自检问题。

讨论协作（4，Alex / Mia / Ethan 按包分配）：

- `discussion_moderation`（Mia）：议程、发言轮次、分歧图、未决问题、收束。
- `academic_debate`（Alex / Ethan）：立场、独立论证、反对论证、回应、让步。
- `viewpoint_challenge`（Ethan）：复述、具体质疑、证据要求、成立条件。
- `collaborative_synthesis`（Mia）：共识、分歧、观点归属、未决问题、下一步。

跨学科与综合（2）：

- `interdisciplinary_reasoning`（Alex / Ethan）：学科接口、机制、冲突与综合结论。
- `knowledge_synthesis`（Alex / Mia / Ethan）：主题、共识、冲突、证据质量、缺口。

### 2.2 模块与加载方式

新增领域模块，沿用 P4 的「persona 选包 → 展开完整 SkillSpec」机制：

- `backend/app/skills/builtin/research.py`
- `backend/app/skills/builtin/pedagogy.py`
- `backend/app/skills/builtin/collaboration.py`
- `backend/app/skills/builtin/interdisciplinary.py`

`backend/app/skills/packs.py` 新增五个包：

| Skill 包 | Skill | 使用 Agent |
| --- | --- | --- |
| `research_methods` | 选题、方法选择、研究设计、质量审查 | Alex |
| `academic_practice` | 文献综述、学术写作、引用整理 | Alex |
| `learning_support` | 知识迁移、错误认知识别 | Mia |
| `discussion_facilitation` | 讨论协调、协作总结、知识综合 | Mia |
| `critical_debate` | 学术辩论、观点质疑、跨学科推理、知识综合 | Alex / Ethan |

同一 Skill 被多个 Agent 引用时仍只注册一次，并合并 `applicable_agents`；`knowledge_synthesis` 的授权为 alex / mia / ethan。

### 2.3 Planner 与意图识别

- `backend/app/skills/planner.py` 增加研究、讨论、跨学科相关分类的执行顺序：
  选题/协调（0）→ 文献/概念（2）→ 方法/理论（3）→ 设计（4）→ 辩论/质疑/跨学科（5）→ 审查/误区（6）→ 写作/协作/迁移/综合（8）→ 引用（9）。
- `backend/app/skills/registry.py` 的 `_INTENTS` 增加三组意图关键词：研究/文献/论文/引用、讨论/辩论/争议/分歧、跨学科/迁移/多学科/综合。
- 规划仍然只做候选检索与排序，不强制每个任务都调用 Skill；无关任务返回 `should_use_skills=false`。

### 2.4 Agent 差异化

| Agent | 新增 Skill 包 | 行为策略变化 |
| --- | --- | --- |
| Alex | `research_methods`、`academic_practice`、`critical_debate` | 研究方法、文献综述、引用核验与辩论使用对应 Skill；文献必须来自真实检索 |
| Mia | `learning_support`、`discussion_facilitation` | 讨论中承担协调与收束，保留观点归属与分歧；先纠正误解再给练习 |
| Ethan | `critical_debate` | 质疑前准确复述，再提可检验证据要求；跨学科要说明接口与冲突 |

`preferred_skills` 同步调整：Alex 增加 `research_quality_review`、`academic_debate`；Mia 增加 `discussion_moderation`、`misconception_detection`；Ethan 增加 `interdisciplinary_reasoning`。

## 3. 自动化测试

```text
115 passed
```

新增 `backend/tests/test_skills_p5.py`（6 项）：

- 研究类 Skill 只在 Alex 可见，Mia / Ethan 不可见；
- Mia 获得迁移、误区、讨论协调与综合能力；Ethan 获得辩论、质疑、跨学科；三者共享 `knowledge_synthesis` 且只注册一次；
- 研究方法 Skill 返回完整方法论与输出契约；
- `literature_review` 没有真实 `academic_search` 证据时返回 `incomplete`，有证据时通过；结果过浅时返回 `failed` 并列出缺失字段；
- Planner 能把研究问题组合为「选题 → 方法」并保持顺序；
- Planner 能命中辩论/质疑 Skill，同时无关问题不被强制规划。

同步更新精确断言：

- `backend/tests/test_skills_p1.py`：Skill 总数 34 → 49；
- `backend/tests/test_tools.py`：Mia 的 Skill 集合增加 5 个 P5 Skill。

## 4. 真实 API 验证

重启后端（`python run_server.py`）后调用真实接口，结果来自 `backend/scripts/p5_results.json`：

| 检查项 | 结果 |
| --- | --- |
| `/api/health` | `status=ok`、`database=ok`、`model_configured=true` |
| `/api/skills` | 总数 49 / 启用 49；alex 33、mia 15、ethan 23 |
| `/api/skills/audit` | `total=49`、`issues=[]` |
| `/api/tools/audit` | 11 个工具、`problems=[]` |
| `/api/skills/plan`（研究） | `research_question_design → research_method_selection → research_quality_review` |
| `/api/skills/plan`（辩论） | `academic_debate → viewpoint_challenge → curiosity_exploration` |

## 5. 真实模型 E2E

三个任务全部真实调用 DeepSeek，未使用 mock。

### 5.1 Alex 研究设计任务

- 任务：`6ae8e183-71f4-4e62-9aaf-61abde254a03`，`completed`，`stop_reason=finish`。
- Token：prompt 28015 / completion 1476。
- 真实工具调用：`use_skill(research_question_design)`、`use_skill(research_method_selection)`、两次 `academic_search`，全部 `success`。
- 输出覆盖研究问题、范围、子问题、候选方法比较与随机对照设计要点，并明确区分「带 AI 的产出」与「独立写作能力」。文献检索结果被用于说明「现有研究多为相关或准实验，因果证据仍是缺口」，没有把检索结果当作因果证据。

### 5.2 三 Agent 讨论任务

- 任务：`dcdcb0c1-1453-4f84-a38f-51bc607c05db`，`completed`，`stop_reason=token_budget`。
- 4 条 Agent 发言：ethan → alex → mia → ethan，topic 为「AI 是否可作为作业主要写作工具」。
- 实际内容形成了真实分歧：Ethan 以「课程考核能力」为边界，Alex 增加「可核查 + 学生承担论证责任」，Mia 提出过程痕迹、可追问性与反事实测试三层检查，Ethan 随后质疑过程痕迹可被表演。没有为达成一致而抹平分歧。
- 需要记录的事实：本任务 `tool_calls=[]`，即模型没有主动调用讨论类 Skill，而是直接讨论；任务在 4 轮后因 token 预算停止，属于真实的多 Agent 成本压力，不是失败。

### 5.3 Alex 文献与引用任务

- 任务：`be3e15ff-9240-4fe0-abeb-d8757823a4db`，`completed`，`stop_reason=finish`。
- Token：prompt 25398 / completion 903。
- 真实工具调用：`academic_search`（large language models in higher education，8 条）与 `citation_verification`（DOI `10.36227/techrxiv.173152523.33767331/v1`），均 `success`，核验状态 `verified`。
- 输出只列工具返回的文献，明确标注 TechRxiv 预印本未经同行评审，并说明「检索结果截断，不对未见内容作推断」，符合引用 Skill 的证据边界。

## 6. 遗留问题

1. **多 Agent 讨论未触发讨论类 Skill**：辩论任务质量达标，但 `tool_calls` 为空。Planner 能给出 `academic_debate` 等候选，实际对话中模型选择了直接发言。是否需要在讨论场景强制注入 Skill 提示，留给 P6 的能力差异与协作优化评估。
2. **多 Agent 讨论 token 压力**：三 Agent 讨论在 4 轮后触发 `token_budget`。当前输出完整，但长讨论需要轮次或预算策略。
3. **文献综述能力受检索源限制**：`literature_review` 依赖 `academic_search` 的返回条数与摘要完整度；本次检索有摘要为空的情况，模型如实标注而不是补写。
4. **文档同步**：`docs/SKILL_SYSTEM.md` 仍是 P1 快照（18 个 Skill），尚未同步到 49 个 Skill 的当前结构，建议在最终文档阶段统一更新。

## 7. 下一阶段建议

P6：三个 Agent 的能力差异化与多 Agent 协作优化。
