# P1 阶段报告：真实 Skill 执行体系与结果机器校验

## 1. 阶段目标

按 `prompt/tool与skill优化.md` 第一阶段第 3、4 项，把原有「18 个 Skill 共用 3 个通用 Handler、只注入一段 Prompt 就算执行」的机制，升级为可注册、可发现、可按需加载、可规划、可驱动工具、可机器校验的分层体系。

本阶段不新增专业领域 Skill，也不新增工具；这些属于后续 P2 / P3。P1 只交付能力架构与真实校验闭环。

## 2. 交付内容

### 2.1 Skill Registry：统一规范与加载期校验

- `SkillSpec` 新增 `required_tools`、`quality_rules`；`id`、`version`、`description`、`input_schema`、`output_schema` 成为加载硬性条件。
- `app/skills/registry.py` 新增加载期校验：
  - JSON Schema 合法性（`Draft7Validator.check_schema`）；
  - 必填参数必须已在 `input_schema.properties` 中声明；
  - `required_tools` 必须能在工具注册表中找到；
  - 质量规则类型与字段完整性；
  - Skill 名称、`id` 全局唯一；授权 Agent 校验。
- `audit()` 检查重复能力与空壳 Skill，并暴露 `GET /api/skills/audit`。
- `catalog.py` 为 18 个现有 Skill 登记机器可校验的质量规则，合并重复元数据；当前审计结果为 `18 / 0 issues`。

### 2.2 Skill Discovery：候选检索带理由

- `match()` 改为「内容相关度 + 触发条件 + 名称命中 + 意图类别」加权，人格偏好只做加权，不能单独让无关 Skill 进入候选。
- `SkillMatch` 新增 `reason`，返回触发条件、共享关键词、意图类别等依据；接口与 Prompt 候选块均展示理由。

### 2.3 Skill Loader：按需加载完整方法论

- 新增 `app/skills/loader.py`：
  - 返回完整步骤、检查点、必填输入、所需工具、输出字段、质量规则、错误处理与能力边界；
  - 返回 `evaluation_contract`（输出 Schema、必填字段、质量规则、提交方式）；
  - 加载状态固定为 `methodology_ready`，明确「尚未提交结果，不能视为执行成功」。

### 2.4 Skill Planner：多 Skill 组合与顺序

- 新增 `app/skills/planner.py`：
  - 任务相关度不足时返回 `should_use_skills=false`，不强制调用 Skill；
  - 同分类去重，按「拆解/整理 → 概念/理论 → 推理/假设 → 核验/评价 → 教学」排序；
  - 汇总所需工具与缺失输入，缺失输入只提示确认，不凭空补全；
  - 暴露 `GET /api/skills/plan`。

### 2.5 Skill Executor：真实驱动工具

- 新增 `app/skills/executor.py`：
  - 支持 `tool_plan` 顺序驱动真实工具，记录 `tool_evidence`（工具名、是否成功、结果、错误、call_id）；
  - 状态区分 `methodology_ready`、`tools_completed`、`tools_failed`、`input_invalid`、`permission_denied`；
  - Skill 未声明的工具会被拒绝执行；
  - 工具失败或缺少必需工具时如实返回失败，不产生成功状态。
- 说明：当前 18 个 Skill 尚未声明 `required_tools`，因此产品链路仍以方法论为主；执行器已用真实 `calculator` 在单测中验证。P2 工具落地、P3 领域 Skill 接入后再绑定。

### 2.6 Skill Evaluator：结构化结果机器校验

- 新增 `app/skills/evaluator.py`：
  - 校验 `output_schema`、必填字段（未声明 `required` 时以全部 properties 为必填）；
  - 执行质量规则：`required_field`、`min_items`、`min_length`、`required_any`；
  - 校验 `required_tools` 是否真实执行成功；
  - 状态 `passed / failed / incomplete`，返回具体 `issues`；
  - 修复次数受 `skill_repair_attempts`（默认 2）限制，禁止无限重试；
  - 明确说明「结构校验通过不代表事实正确」。

### 2.7 接入 `use_skill`、事件与前端

- `use_skill` 支持两种调用：
  1. 只传 `skill + input`：返回完整方法论，`status=methodology_ready`；
  2. 传 `skill + input + result`：执行机器校验，返回 `passed/failed/incomplete` 与 `issues`。
- 结果提交只回传校验结论与必填字段，不回灌完整方法论，避免 token 膨胀。
- 新增 `GET /api/skills/{name}`、`POST /api/skills/{name}/evaluate`。
- 事件链：
  - `skill_loaded`：已加载方法论，前端显示为进行中；
  - `skill_evaluated`：结果校验状态与 issues；
  - `skill_completed`：仅在校验 `passed` 时发出。
- 前端同步调整：不再把「加载 Skill」直接显示为成功，只有机器校验通过才显示完成。

### 2.8 配置调整

- `max_output_tokens` 800 → 1600：结构化结果提交需要足够输出空间，避免 JSON 被截断。
- `task_token_budget` 12000 → 32000：一次 Skill 流程至少包含「加载方法论 → 提交结果 → 最终回答」3 次模型调用，原预算会在最后一次回答前耗尽。预算仍只是安全上限，不是停止机制。
- `use_skill` 单任务上限 3 → 6：支持多 Skill 组合与有限修复。
- 同步更新 `backend/.env` 与 `.env.example`；此前 `.env` 覆盖了代码默认值，已修正。

## 3. 验证结果

### 单元与接口测试

- 全量后端测试：`64 passed`（P0 原有 51 项 + P1 新增 13 项）。
- P1 测试覆盖：注册规范/审计、发现理由、加载契约、规划顺序与不强制调用、工具真实执行与失败、结果校验通过/失败/证据缺失、`use_skill` 两阶段调用、API 端点。

### 真实模型端到端

脚本：`backend/scripts/p1_verify.py`，结果：`backend/scripts/p1_results.json`，**12/12 通过**。

真实任务 `aa369edc-9115-4487-8ec5-1a8364e2a78d`：

- 模型调用 3 次，`use_skill` 2 次；
- 第一次返回 `methodology_ready`；
- 第二次提交结构化 `result`，机器校验 `passed`；
- 最终回答 319 字；
- 未出现「只加载就标记成功」的情况。

## 4. 已知边界

- 现有 18 个 Skill 仍是方法论型，未声明工具；真正的领域化 Skill 与工具绑定在 P2 / P3。
- Evaluator 只做结构与执行证据校验，不做事实核验；事实正确性仍需来源与工具证据。
- 对话级「最终自然语言回答」的字段校验尚未强制；当前校验对象是 Skill 结构化结果。
- `skill_repair_attempts` 依赖模型在下一轮按 `issues` 自行修复，受工具调用上限约束。

## 5. 下一阶段

按提示词顺序进入 P2：先建工具分类与注册规范，再优先实现 A 类基础工具（Calculator、Python Sandbox、Statistics、Data Visualization、DateTime、Unit Converter），每个工具提供真实执行、参数 Schema、权限、超时、错误处理与独立测试。
