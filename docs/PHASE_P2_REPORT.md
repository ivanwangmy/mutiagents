# P2 阶段报告：基础工具生态与真实执行验证

## 1. 阶段目标

按 `prompt/tool与skill优化.md` 的 P2 要求，完成 A 类基础工具：Calculator、Python Sandbox、Statistics、Data Visualization、DateTime、Unit Converter，并为每个工具提供真实的参数 Schema、权限、超时、结构化错误、审计元数据与独立测试。

本阶段不涉及网络搜索、网页读取、学术检索等 B 类工具，这些属于 P3。

## 2. 交付内容

### 2.1 工具注册规范与审计（P2-1）

- `ToolDefinition` 新增 `version`、`security_level`、`permission`、`tags`，并提供 `validate()`：
  - 名称必须符合小写蛇形命名；
  - `parameters` 必须是 `type=object` 的 JSON Schema；
  - 分类、风险等级、安全等级必须来自固定枚举；
  - 声明 `requires_isolation` 时安全等级必须为 `isolated`；
  - 版本号必须形如 `1.0.0`。
- `ToolRegistry.register()` 在注册前强制校验，重复注册直接失败。
- 新增 `ToolRegistry.audit(usage)`：检查注册问题、未授权工具、Agent 引用了未注册工具、分类覆盖情况。
- 新增 `GET /api/tools`（真实元数据 + 可用 Agent）与 `GET /api/tools/audit`。

### 2.2 Calculator（P2-2）

- 支持四则运算、幂、取模、百分比（`200*15%`）、根号、指数、对数、三角函数与 `hypot` 等。
- 使用 AST 白名单求值，禁止任意 `eval`。
- 防护：表达式长度、指数绝对值、`factorial` 参数上限；结果必须是有限数值。

### 2.3 Python Sandbox（P2-2）

- 隔离子进程执行，限制内存、超时，禁止文件、网络与系统调用，只允许白名单模块。
- 返回结构化状态：`status`、`stdout`、`stderr`、`error`、`truncated`、`timeout_seconds`、`memory_limit_mb`。
- 执行失败时由 handler 返回 `ToolResult(ok=False, error_type="execution")`，不把失败伪装成成功。
- `ToolExecutor` 支持 handler 直接返回 `ToolResult`，统一记录真实状态与错误类型。

### 2.4 Statistics（P2-3）

- `describe`：count、sum、mean、median、mode、min、max、range、Q1/Q3/IQR、样本与总体方差/标准差。
- `correlation`：Pearson 与 Spearman（并列值取平均秩），返回 `r`、`p_value`、显著性判断与相关强度解释。
- `regression`：最小二乘斜率、截距、`r2`、残差标准差与方程。
- `ttest`：单样本、配对、独立样本（默认 Welch 校正，可选合并方差），支持双尾/单尾。
- 环境未安装 scipy，因此 p 值使用标准库实现的正则化不完全 Beta 函数与 t 分布 CDF 计算，不是近似查表或伪造结果。
- 输入校验：拒绝空数组、布尔值、非有限数值、长度不一致、零方差等。

### 2.5 Data Visualization（P2-4）

- 支持 `line`、`bar`、`scatter`、`pie`、`histogram`、`distribution`。
- 返回前端可直接渲染的结构化数据，不返回绘图代码：
  - 类目图：`labels` + `series[].data`；
  - 饼图：`items[]` 含 `label/value/percent`；
  - 散点图：`points[]` 含 `x/y`；
  - 直方图/分布图：真实分箱后的 `bins[]`、频数与密度序列。
- 分箱数量可指定，省略时按 `sqrt(n)` 自动选择；所有计数与密度均为真实计算。
- 附带 `summary` 与 `render_hint`，便于模型解释和前端实现。

### 2.6 DateTime 与 Unit Converter（P2-5）

- DateTime：当前时间、时间差、时区转换、日期加减（天/周/月/年等）、自定义格式。
- Unit Converter 覆盖：
  - 长度、面积、体积、质量、温度、速度、数据容量、万/亿等数量单位；
  - 支持英文符号与常见中文名称（公里、斤、亩、摄氏度、GB 等）；
  - 温度以摄氏度为中间基准；数据容量明确说明使用 1024 进制。

### 2.7 Agent 工具权限（P2-6）

工具权限仍只来自 persona 的 `tool_permissions`，未配置的工具不会下发给模型，也无法被 `ToolExecutor` 执行。

| Agent | 已授权工具 |
| --- | --- |
| Alex | calculator、datetime、python_sandbox、statistics、data_visualization、unit_converter、use_skill |
| Mia | calculator、datetime、data_visualization、unit_converter、use_skill |
| Ethan | calculator、datetime、python_sandbox、statistics、unit_converter、use_skill |

设计原则：教师拥有完整分析与验证工具；助教侧重讲解与图表；学生可验证计算与统计，但不拥有图表工具。单测同时断言「Mia 拿不到 python_sandbox / statistics」「Ethan 拿不到 data_visualization」，防止越权。

## 3. 验证结果

### 3.1 全量自动化测试

- 后端全量：`79 passed`（P0 原 51 + P1 新增 13 + P2 新增 15）。
- 工具相关（tools + batch）：`33 passed`。
- 覆盖：注册校验与审计、权限集合、描述统计、相关与回归、t 检验 p 值、图表结构、分箱计数、单位换算、温度换算、非法输入。

### 3.2 真实 API 验证

服务使用 `run_server.py` 真实启动，连接 PostgreSQL 与真实模型配置。

`GET /api/tools/audit` 返回：

```json
{
  "ok": true,
  "tool_count": 6,
  "by_category": {
    "math": ["calculator", "unit_converter"],
    "datetime": ["datetime"],
    "data": ["python_sandbox", "statistics", "data_visualization"]
  },
  "problems": [],
  "warnings": []
}
```

`GET /api/tools` 返回 6 个真实工具 + 虚拟 `use_skill`，每个工具均带 `version`、`security_level`、`permission`、`tags` 与 `allowed_agents`，权限分配与 persona 一致。

### 3.3 真实模型端到端

任务 `c51b985c-44c6-4645-b8f5-447ff5649988`（Alex）：

- 用户要求必须调用统计工具，禁止心算；
- 模型真实调用 `statistics`，参数为 `{"action":"describe","data":[2,4,4,4,5,5,7,9]}`；
- 工具状态 `success`，返回 `mean=5.0`、`median=4.5`、`variance=4.5714285714`、`std=2.1380899353`、`q1=4.0`、`q3=5.5`；
- 模型调用 2 次、任务 `completed`，最终回答基于工具结果。

说明：工具结果来自真实执行，不是 mock 或预设文本。

## 4. 已知边界

- 环境中没有 scipy；t 检验与相关系数 p 值使用标准库数值计算，适合常规教学数据，极端自由度或极端尾部需谨慎解释。
- Data Visualization 目前交付后端结构化图表数据；前端尚未接入图表渲染组件，图表可见性需在后续前端任务中完成。
- Statistics 只覆盖线性关系与基础检验，不包含多元回归、方差分析、非参数检验等高级方法。
- Python Sandbox 仍受白名单模块限制，不能替代完整数据分析环境。
- 本阶段未实现网络搜索、网页读取、学术检索与来源核验。

## 5. 下一阶段

按提示词进入 P3：网络信息检索工具（Web Search、Web Page Reader、Academic Search、Citation Verification、Knowledge Retrieval 等），要求真实网络访问、来源区分、失败处理与引用证据链。
