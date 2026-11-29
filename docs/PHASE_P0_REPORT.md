# P0 阶段报告：原生 Function Calling、多工具执行、权限与预算

本轮按 `prompt/tool与skill优化.md` 的第八阶段顺序推进，先完成 P0 底层能力架构，未提前开发 P1 及之后的 Skill 扩展与工具生态。

## 一、修改文件清单

| 文件 | 变更 |
| --- | --- |
| `backend/app/model/base.py` | `ModelProvider` 协议新增 `supports_native_tools` 能力位 |
| `backend/app/model/deepseek.py` | 声明 `supports_native_tools = True` |
| `backend/app/core/config.py` | 新增 `task_max_tool_calls`、`tool_max_parallel`、`tool_retry_delay_seconds` |
| `backend/app/core/budget.py` | 新增调用前预算计划 `plan_model_call()` |
| `backend/app/tools/base.py` | `ToolDefinition` 新增 `parallel_safe`、`max_retries`；`ToolContext` 新增任务总调用上限 |
| `backend/app/tools/executor.py` | 新增 `execute_batch()`；工具失败重试；事件保持不变 |
| `backend/app/agents/graph.py` | 单 Agent 改为批执行；模型调用前做预算计划并收缩输出 |
| `backend/app/agents/executor.py` | 流式路径改为批执行；预算计划；补充 `agent_tool_call` 事件（mode=native） |
| `backend/app/agents/discussion.py` | 多 Agent 回合改为原生 Function Calling 多轮循环；批执行；预算计划；工具事件区分 native/decision |
| `backend/app/tools/builtin/python_sandbox.py` | UTF-8/GBK 解码回退；错误信息附带 stderr |
| `backend/app/tools/builtin/sandbox_runner.py` | 子进程 stdout/stderr 强制 UTF-8 |
| `backend/tests/test_tool_batch.py` | 新增 6 项单测（并行、顺序、总限额、重试、预算、能力位） |
| `backend/scripts/p0_verify.py` | 新增 4 项真实 API 端到端验收脚本 |
| `backend/scripts/p0_results.json` | 真实验收证据 |

## 二、修改原因

1. 原多 Agent 的 `USE_TOOL` 依赖 JSON 决策协议，未使用模型原生工具调用；单轮只能执行一个工具。
2. 工具调用缺少任务级总次数、并发上限与瞬时失败重试。
3. 预算只在调用前做粗略判断，最后一次调用可能突破总预算，或生成被截断的空回答。
4. Windows 下 Python 沙箱中文 stderr 存在编码风险，错误信息可能乱码或丢失。

## 三、架构变化

### 1. 统一工具调用协议

- 模型层显式声明是否支持原生工具调用；DeepSeek 通过 OpenAI 兼容接口声明 `supports_native_tools = True`。
- 原生链路：`模型请求 → 原生 tool_calls → 权限检查 → 参数校验 → 批量执行 → role=tool 按 call_id 回填 → 模型继续决策`。
- 多 Agent 回合优先走原生工具循环（最多 4 轮）；原生工具不可用时才回退 `USE_TOOL` JSON，并在事件中标记 `mode=native` / `mode=decision`，不混淆两种路径。

### 2. 多工具批执行引擎

`ToolExecutor.execute_batch()` 的并行规则：

- 仅 `parallel_safe=True` 且同一轮内名称互不相同的工具并行；
- 同名工具串行，避免单工具配额竞争；
- 未注册、未授权、非并行安全的工具按原始顺序串行；
- 结果始终按传入顺序返回，保证 `tool_call_id` 正确回填；
- 并发数受 `tool_max_parallel` 限制。

### 3. 权限与限流

- 保留 Agent 单工具配额；
- 新增任务级工具调用总数上限 `task_max_tool_calls`；
- 并发上限 `tool_max_parallel`；
- 瞬时失败可按 `ToolDefinition.max_retries` 重试，默认不重试；
- 参数错误（validation）不消耗配额，超时/执行错误消耗配额。

### 4. 预算修复

`plan_model_call()` 在每次模型调用前计算：

```
可用 = 总预算 - 已花费 - 预计 prompt - 安全余量(200)
可用 < 120        → 拒绝调用，明确返回预算不足
可用 < 请求输出   → 收缩 max_tokens 后调用
```

单 Agent、流式、多 Agent 三条路径均已接入；工具摘要调用同样受预算约束，预算不足时直接回传真实工具结果而不编造。

## 四、新增与变更能力清单

- 原生多工具调用（单轮多个 `tool_calls`）。
- 独立工具并行执行与结果顺序保证。
- 任务级工具调用总预算与并发上限。
- 工具瞬时失败重试。
- 模型调用前预算预留与输出收缩。
- 多 Agent 原生 Function Calling 多轮循环。
- 工具事件区分原生调用与兼容决策调用。
- Windows 沙箱 UTF-8 输出与中文错误回传。

本阶段未新增 Skill 或业务 Tool（属于 P1/P2 范围）。

## 五、独立测试结果

```
pytest tests -q --import-mode=importlib
51 passed
```

新增 6 项单测全部通过：

1. 独立工具确实并发启动；
2. 同名工具串行且结果顺序不变；
3. 任务总调用上限生效；
4. 瞬时失败重试后成功；
5. 预算充足/收缩/耗尽三种计划正确；
6. DeepSeek 声明原生工具调用能力。

## 六、真实 Agent 端到端测试

脚本：`backend/scripts/p0_verify.py`，真实调用后端与 DeepSeek，无 Mock。

| 场景 | 结果 | 关键证据 |
| --- | --- | --- |
| 单 Agent 同一轮多工具 | PASS | 同一轮原生调用 `calculator, calculator, datetime`，两条乘积均正确，所有 `agent_tool_call` 均早于首个完成事件 |
| 流式多工具 | PASS | 流式回答同时包含 `24642` 与 `147852`，`tool_rounds >= 1` |
| 多 Agent 原生工具 | PASS | Alex 回合出现 `mode=native` 的 calculator 调用，结果 `4821×37=178377` |
| 沙箱中文错误 | PASS | `ValueError('中文错误：参数不合法')` 原样回传中文，无乱码 |

详细证据：`backend/scripts/p0_results.json`。

## 七、遗留问题

1. 工具结果缓存尚未实现；当前不做缓存，避免过期结果污染。
2. 工具依赖关系未做显式依赖图，跨工具的顺序依赖由模型分轮决策保证。
3. 多 Agent 的 `USE_TOOL` JSON 兼容路径仍保留（原生工具不可用时使用），不是默认路径。
4. `output_schema` 最终答案机器校验尚未实现（P1 之后）。
5. 讨论终止仍以 `FINISH` 与 token 预算共同控制，预算只作安全约束。
6. 网络、学术、文件类工具尚未开发（P3/P7）。
7. Skill 仍是静态方法论，尚未形成 Discovery/Planner/Executor/Evaluator 分层（P1）。

## 八、下一阶段建议（P1）

按提示词顺序进入 P1：

1. Skill Registry 统一注册与版本管理。
2. Skill Discovery：按任务检索候选 Skill。
3. Skill Loader：按需加载方法论内容。
4. Skill Planner：决定 Skill 组合与顺序。
5. Skill Executor：让 Skill 真实驱动 Tool 组合，而不是仅注入 Prompt。
6. Skill Evaluator：按 `output_schema` 与质量规则做机器校验，并对无效结果有限次修复。
