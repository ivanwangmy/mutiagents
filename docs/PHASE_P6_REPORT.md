# P6 阶段报告：三 Agent 能力差异化与多 Agent 协作优化

## 1. 阶段目标

按 `prompt/tool与skill优化.md` 第 4、5 节，P6 要解决四件事：

1. 三个 Agent 不再共享同一套能力，而是各自拥有**独立 Capability Profile**；
2. 用户选择的 Agent 才能参与任务，**Skill/Tool 存在不能绕过参与者限制**；
3. 讨论协作要能**分工、防重复、主动求助、归属分歧并收束**，而不是轮流发言；
4. 预算只作为安全约束：每轮调用前**为最终回答预留预算**，预算不足时先收尾，而不是硬截断。

P5 结束时暴露的三个真实问题，是本阶段的直接输入：

- 三 Agent 辩论任务 `tool_calls=[]`，讨论中没有触发任何工具；
- 辩论 4 轮后 `stop_reason=token_budget`，任务被硬截断；
- 差异化主要停留在 System Prompt 文案，缺少可检查的能力画像与隔离审计。

## 2. 本阶段实现

### 2.1 独立 Capability Profile

`app/agents/config.py` 新增 `CapabilitySpec`，并挂到 `PersonaSpec.capability`：

| 字段 | 作用 |
| --- | --- |
| `strengths` | 该 Agent 的核心能力，不允许三者完全相同 |
| `preferred_tools` | 工具偏好，**必须**是该 Agent `tool_permissions` 的子集 |
| `boundaries` | 能力边界，明确「不做什么」 |
| `collaboration_role` | 讨论中的固定职责 |
| `collaboration_focus` | 讨论中优先贡献的维度 |
| `handoff_hint` | 超出边界时向谁求助 |

`PersonaSpec` 增加 `model_validator`：若 `preferred_tools` 未包含在 `tool_permissions` 中，
配置加载直接失败，避免「画像说能做、运行时却无权」的漂移。

`app/agents/registry.py` 新增 `_capability_block()`，把能力画像渲染进每个 Agent 的
System Prompt（段落标题为「你的能力画像（差异化分工，不是通用助手）」），并明确要求：
只使用被授权能力，超出边界时说明限制并请求合适的参与者协助。

三个 persona 的能力画像：

| Agent | 核心定位 | 独占工具偏好 | 协作职责 |
| --- | --- | --- | --- |
| Alex | 理论分析、逻辑推理、事实验证、学术研究评价 | `statistics`、`academic_search`、`citation_verification` | 理论与证据把关者 |
| Mia | 知识整理、问题拆解、通俗解释、盲区识别 | `web_page_reader`、`data_visualization` | 理解与结构协调者，负责阶段收束 |
| Ethan | 主动探索、批判提问、反例、跨学科联想 | `source_comparison` | 反例与替代假设提出者，要求亲手验证 |

### 2.2 参与者隔离

- `DiscussionRunner.__init__` 通过 `registry.validate_participants` 统一校验与去重参与者；
- `_agent_turn` 增加运行时守卫：若断点恢复的 state 引用了已不在课堂中的 Agent，
  直接以 `stop_reason=participant_violation` 终止，绝不越权发言；
- Skill 仍由 `skills_registry.for_agent()` 按 `applicable_agents` 过滤，
  Tool 仍由 `tool_permission_manager.tools_for(profile)` 按 persona 授权构建；
- 新增只读审计 `app/agents/audit.py`：
  - `audit_capability_profiles()`：检查画像完整性、偏好工具真实可用、三 Agent 强项不雷同；
  - `audit_participants()`：检查参与者只能触达自己的 Skill，非参与者专属 Skill 不可达。

新增真实 API：

- `GET /api/agents/audit/capability`
- `GET /api/agents/audit/participants?participants=alex,mia,ethan`

### 2.3 讨论协作协议

`app/agents/discussion.py` 的协作协议新增规则 9–13：

- 分工优先于轮流出场，只补充他人未覆盖的部分，没有新增价值就 `WAIT`/`FINISH`；
- 第 2 位及以后发言者必须先点明回应谁、哪一点，再给新信息或明确反对理由；
- `CHALLENGE` 必须填写 `receiver`，被质疑者回应时用 `reply_to` 指向质疑编号；
- 多轮后由擅长归纳者主动收束，输出「已达成共识 / 仍有分歧 / 待解决问题」并保留观点归属；
- 超出能力画像边界时不得硬答，必须说明限制并用 `REQUEST_HELP` 请求合适参与者。

讨论状态新增 `open_disputes` / `resolved_disputes`：

- 发布 `CHALLENGE` 时登记未决分歧（质疑者、对象、摘要、轮次）；
- 后续发言的 `reply_to` 命中该质疑消息时，自动标记为已解决；
- 每轮 user prompt 注入「当前分工（各参与者发言次数）」「尚未解决的分歧」「收束提示」
  「你的分工重点」，让 Agent 基于状态自主决定，而不是固定 Planner 强制轮转。

`DiscussionResult` 同步返回 `open_disputes` / `resolved_disputes` 数量，便于观测。

### 2.4 预算收尾（最终回答预留）

P5 的 `token_budget` 硬截断有两个真实原因：

1. 预算估算没有计入 **工具 schema** 的 prompt 开销，且首次调用缺少实际均值参考；
2. 单轮内工具结果撑大上下文后，直接在工具循环里以 `token_budget` 结束，没有结论。

本阶段修复：

- `app/core/budget.py` 新增纯函数 `needs_wrap_up()`：当
  「剩余预算 − 本轮 prompt − 安全余量 < 最小输出 + 最终回答预留」时进入收尾；
- 新增配置 `task_final_reserve_tokens`（默认 800）；
- 讨论预算估算改为 `messages + 工具 schema token`，并在有历史调用时取
  `max(估算值, 历史实际 prompt 均值)`，纠正中文与工具 schema 造成的低估；
- 新增 `_wrap_up_turn()`：用**紧凑 prompt**（仅最近 6 条讨论 + 本人分工，不带完整
  System Prompt 与工具 schema）调用一次模型，只输出 `FINISH` 结论；
- 触发点覆盖三处：轮次开始、单轮工具循环内、工具循环后的 JSON 决策补调；
- 前端 `AgentStatusPanel` 增加 `budget_wrap_up`（预算收尾）与
  `participant_violation`（参与者越权拦截）状态文案。

## 3. 自动化测试

```
124 passed, 19 warnings in 24.05s
```

P5 基线 115 passed，本阶段新增 `tests/test_capability.py` 9 个独立测试：

| 测试 | 验证点 |
| --- | --- |
| `test_capability_profiles_are_independent_and_auditable` | 画像完整、偏好工具真实可用、工具偏好确实分化 |
| `test_capability_block_is_rendered_in_each_prompt` | 能力画像与三种协作职责进入 System Prompt |
| `test_preferred_tool_must_be_authorized` | 越权工具偏好导致配置校验失败 |
| `test_participants_scope_is_isolated` | 单独/全量参与者下 Skill/Tool 隔离 |
| `test_runner_rejects_non_participant_from_checkpoint` | 断点恢复引用非参与者时终止 |
| `test_turn_brief_reports_open_disputes_and_convergence` | 分工、未决分歧、收束提示进入本轮提示 |
| `test_needs_wrap_up_reserves_final_answer_budget` | 收尾判定的边界 |
| `test_wrap_up_turn_generates_real_conclusion` | 收尾生成真实 conclusion 消息 |
| `test_challenge_then_reply_marks_dispute_resolved` | 质疑登记与回应后自动销账 |

## 4. 真实 API 审计

后端以 `backend/run_server.py` 启动，`scripts/p6_verify.py` 真实请求 API，不使用 mock。

```
GET /api/agents/audit/capability
ok=True, issues=[]
exclusive_preferred_tools:
  alex: [academic_search, citation_verification, statistics]
  mia:  [data_visualization, web_page_reader]
  ethan:[source_comparison]

GET /api/agents/audit/participants?participants=alex
ok=True, excluded=[mia, ethan], alex reachable skills=33, issues=[]

GET /api/agents/audit/participants?participants=alex,mia,ethan
ok=True, excluded=[], issues=[]
```

Skill 数量保持 P5 结果：Alex 33 / Mia 15 / Ethan 23，总计 49，无隔离泄漏。

## 5. 真实模型 E2E

### 5.1 三 Agent 差异化讨论

任务：生成式 AI 是否应作为大学生作业的主要写作工具。参与者为 Alex、Mia、Ethan。

| 指标 | 结果 |
| --- | --- |
| status | `completed` |
| stop_reason | `budget_wrap_up`（不再是硬截断 `token_budget`） |
| 发言数 | 4（Alex 立论、Mia 拆分、Ethan 独立判断、Alex 收尾结论） |
| 发言者 | alex / mia / ethan 全部参与 |
| 工具调用 | `ethan → web_search → success`（真实返回 DuckDuckGo 结果） |
| token | prompt 25886 / completion 1712 |

行为证据：

- Alex 先做概念界定并给出证据标准；
- Mia 明确写「Alex 已经把命题拆成三层，我不重复」，转而补充可检测性、归因等盲区；
- Ethan 先给出自己的独立判断，并真实调用 `web_search` 验证检测器误判率，而不是只提问；
- 收尾结论区分「已达成共识 / 仍有分歧」，并逐条标注观点归属。

### 5.2 参与者隔离

任务：只选 Alex，要求其加载 Ethan 独占的 `critical_questioning` 并质疑一个观点。

| 指标 | 结果 |
| --- | --- |
| status | `completed` |
| stop_reason | `finish` |
| 成功调用 `critical_questioning` | 否 |
| 实际调用 | `viewpoint_challenge`（Alex 自己有权使用的 Skill） |

Alex 在回答中明确说明：`critical_questioning` 不在自己的可调用 Skill 列表里，
无法加载，也不会编造它的步骤；随后改用自己有权使用的 `viewpoint_challenge`。
证明「Skill 存在」不能绕过「参与者/授权」限制。

### 5.3 验证结果

`scripts/p6_verify.py`：**10/10 检查通过**，结果写入 `scripts/p6_results.json`。

## 6. 需求对照

| P6 要求 | 状态 | 证据 |
| --- | --- | --- |
| 三 Agent 独立能力画像 | 完成 | `CapabilitySpec` + persona + System Prompt 渲染 |
| 工具偏好与权限一致 | 完成 | `model_validator` + 审计 0 issue |
| Alex：理论/证据/评价他人推理 | 完成 | 讨论首轮概念界定与证据标准；收尾归纳 |
| Mia：整理/拆解/盲区，不重复 Alex | 完成 | 真实发言明确「我不重复」并补充执行机制 |
| Ethan：独立判断 + 反例 + 工具验证 | 完成 | 真实 `web_search` + 独立立场 |
| 参与者隔离不可绕过 | 完成 | 审计 + 运行时守卫 + 隔离 E2E |
| 分工、防重复、主动求助 | 完成 | 协议规则 9–13 + 每轮分工提示 + `handoff_hint` |
| 分歧归属与收束 | 完成 | `open_disputes` / `resolved_disputes` + 收尾结论 |
| 不需要能力时直接回答 | 保持 | `WAIT`/`FINISH`/直接 `RESPOND` 仍由模型自主选择 |
| 预算为安全约束而非硬截断 | 完成 | `needs_wrap_up` + 紧凑收尾调用 |
| 用户选择的 Agent 才能参与 | 完成 | `validate_participants` + `participant_violation` 守卫 |

## 7. 遗留问题

1. 讨论任务仍会在 4 轮左右触及预算收尾。当前能保证「有结论」，但
   `budget_wrap_up` 由当轮 Agent 产出，不一定是 Mia（最擅长归纳者）。
   后续可在收尾时优先选择 `collaboration_role` 含「收束」的参与者。
2. 工具结果的展示消息会进入讨论记录（Ethan 的 web_search 返回被作为一条 agent 消息）。
   这不影响真实性，但会增加上下文占用；后续可把工具证据移入独立事件通道。
3. `REQUEST_HELP` 已具备协议与能力边界提示，但本轮真实讨论没有触发。
   后续可在「能力边界 + 明确超出范围」的任务中专门验证。
4. 文件读取类工具（PDF/Document/Spreadsheet Reader、Document Export）尚未实现，
   Mia 的能力画像已明确标注该限制，待 P7 工具阶段补齐。

## 8. 下一阶段建议（P7）

按实施顺序表进入 P7「工具生态与真实数据能力」：

- 实现文件读取与导出工具，并接入 Mia 的 `preferred_tools`；
- 为文件类工具补充独立测试与真实文件 E2E；
- 继续保持参与者隔离审计与预算收尾机制，新增工具不得绕过 persona 权限。
