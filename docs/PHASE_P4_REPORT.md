# P4 阶段报告：扩展 Skill 专业能力体系

日期：2026-11-23
范围：第三阶段（经济学与数字经济、人工智能、数据科学领域 Skills）

## 1. 阶段目标

把此前 18 个共用 3 个通用 Handler 的 Skill，升级为具备领域方法论、输入输出契约、所需工具与机器可校验质量规则的 Skill 体系；并保证 Skill 结果能拿到真实工具证据，而不是仅注入 Prompt 就判定成功。

## 2. P4-1 盘点结论

- 原有 18 个 Skill 的元数据（ID、Schema、质量规则）完整，但执行步骤高度抽象，领域内容不足。
- 执行框架（registry / loader / planner / executor / evaluator）与 `/api/skills*` 接口已在 P1 建好，本阶段不重复造轮子。
- 关键缺口：`use_skill` 提交结果时没有携带工具证据，导致带 `required_tools` 的领域 Skill 永远无法通过校验。

## 3. 本阶段实现

### 3.1 工具证据链（真实修复）

- `ToolContext` 新增 `success_counts`，只记录真实执行成功的工具。
- `ToolExecutor` 在成功、超时、执行异常时分别记录成功/失败状态。
- `use_skill` Handler 读取当前任务上下文，把成功工具列表作为 `SkillRun.executed_tools` 交给 evaluator。
- discussion / executor / graph 三条执行路径都持久化 `tool_success_counts`，跨轮次不丢失证据。

### 3.2 领域 Skill 注册方式

- 新增 `app/skills/packs.py`：persona 用 `skill_packs` 选择能力包，加载时展开为完整 `SkillSpec`，并写入 Prompt、`use_skill` 说明与注册表。
- 同一 Skill 被多个 Agent 共享时合并 `applicable_agents`，不重复注册。
- 领域定义按学科拆分，避免 30+ 个 Skill 在三个 YAML 中重复：
  - `app/skills/builtin/economics.py`
  - `app/skills/builtin/ai_cs.py`
  - `app/skills/builtin/data_science.py`
- 新增 `app/skills/quality.py`，统一构造 `required_field / min_items / min_length / required_any` 规则。

### 3.3 新增 16 个领域 Skill（总数 18 → 34）

经济学与数字经济（6）：

| Skill | 所需工具 | 核心产出 |
| --- | --- | --- |
| `microeconomics_analysis` | 无 | 框架、前提、推导、成立条件、经验边界 |
| `macroeconomics_analysis` | 无 | 指标口径、传导链、政策取舍、数据说明 |
| `econometric_analysis` | `statistics` | 模型设定、识别假设、真实估计、因果边界 |
| `cost_benefit_analysis` | `calculator` | 成本收益分解、NPV/回收期、决策规则 |
| `digital_economy_analysis` | 无 | 口径界定、作用机制、证据、测量局限 |
| `platform_economy_analysis` | 无 | 双边结构、倾斜定价、网络效应、治理风险 |

人工智能与计算机（5）：

`ai_concept_analysis`、`machine_learning_analysis`、`llm_mechanism_explanation`、`agent_architecture_analysis`、`code_explanation`

数据科学（5）：

| Skill | 所需工具 |
| --- | --- |
| `data_cleaning` | `python_sandbox` |
| `exploratory_data_analysis` | `statistics` |
| `statistical_analysis` | `statistics` |
| `regression_analysis` | `statistics` |
| `data_interpretation` | `statistics` |

### 3.4 Agent 差异化配置

| Agent | skill_packs | 定位 |
| --- | --- | --- |
| Alex | `economics_method`、`economics_digital`、`ai_core`、`data_analysis`、`data_prep` | 理论、计量验证、学术严谨 |
| Mia | `economics_digital`、`ai_literacy` | 整理、通俗解释、降低门槛 |
| Ethan | `economics_critical`、`ai_core`、`data_analysis`、`data_prep` | 质疑、反例、边界与迁移 |

同时更新三份 persona 的 `skill_policy`、`preferred_skills`、`answer_checks`，并在 System Prompt 中真实出现各 Agent 的领域 Skill。

## 4. 验证结果

### 4.1 自动化测试

```text
109 passed
```

新增覆盖：

- 领域包按 Agent 隔离，共享 Skill 只注册一次；
- 计量/成本收益/EDA/数据清洗在没有真实工具证据时返回 `incomplete`，真实执行后返回 `passed`；
- 结果字段过浅时 evaluator 返回 `failed` 并列出字段；
- `planner` 能从经济学问题规划出 `econometric_analysis`；
- Skill 匹配不相关问题时返回空，概念题优先命中 `concept_explanation`；
- 差异化配置真实写入 System Prompt。

### 4.2 真实 API

```text
GET /api/tools/audit  -> ok=true, tool_count=11, problems=[], warnings=[]
GET /api/skills/audit -> total=34, issues=[]
GET /api/skills       -> alex 22 / mia 10 / ethan 19 个可用 Skill
GET /api/skills/plan  -> 回归 + 引用核验任务规划出 2 个 Skill，并提示需真实调用 statistics
```

### 4.3 真实模型 E2E

1. 经济学 + 数据组合任务（Alex / Mia / Ethan）
   - 任务 `464e1d7c-1c19-4265-bbc2-949e2d0c58a0`：completed；
   - Alex 加载 `econometric_analysis` 方法，真实调用 `statistics`，回答报告斜率 1.99、截距 0.05、R²=0.9973；
   - Ethan 提出 n=5、遗漏变量与反向因果的反例，Alex 公开修正结论强度。
2. 学术核验任务（Alex）
   - 任务 `f8dd430d-7fc3-45a5-9f75-18a7f9da854d`：completed；
   - `academic_search` 命中真实 Crossref 记录，`citation_verification` 返回 verified/high；
   - 模型明确区分“文献元数据真实”与“结论正确”，并用平台经济学给出赢家通吃的成立条件与失效条件。
3. 失败记录（如实保留）
   - 任务 `12cb51d4-f749-47c5-863a-614b4e7ae09d`：failed，`stop_reason=token_budget`；
   - 原因：模型连续 4 次检索（2 次成功、2 次被次数上限拦截），学术结果的摘要体积耗尽任务预算。

## 5. 已知限制与下一阶段

1. Skill 结果提交依赖模型主动第二次调用 `use_skill`；当前 E2E 中模型只加载方法论、未提交结构化结果。工具证据校验已可用，但尚未强制每个任务都提交。
2. `academic_search` 返回摘要较大，容易触发任务 token 预算上限；后续应做结果截断或分页摘要。
3. 本阶段只覆盖经济学、AI、数据科学；研究方法、教学法、讨论协作与跨学科能力属于下一阶段（P5）。
4. 平台/数字经济类 Skill 不强制工具，适合理论分析；有真实数据时应组合 `statistics` 或 `web_search`。
