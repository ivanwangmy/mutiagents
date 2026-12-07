# 专业教学智能体真实模型基线

第 5 轮已执行，见 [最终验收与证据边界](AGENT_ROUND5_ACCEPTANCE.md)和[全部真实回答](AGENT_ROUND5_ALL_OUTPUTS.md)。相关回归 390 项通过；新增真实任务 29 条完成、1 条在 120 次请求上限处中止，另复用 6 条第 4 轮基线。独立验证仍失败，不能认定整体优化通过；历史原分和失败记录均保留。

第 4 轮结果见 [学习产物交付与证据采用](AGENT_ROUND4_DELIVERY.md)和[全部真实输出](AGENT_ROUND4_ALL_OUTPUTS.md)。最终相关回归 367 项通过；3 个重点用例修改前后各两次真实验证已完成，原始及中间失败记录全部保留。质量验收部分达标，仍有题组情境和来源字段错误；不要仅凭模型评分认定全部通过，也不要覆盖历史数据继续挑选高分。

## 固定配置

- 测试集版本：`1aa4ec69ab62ff925e54c66cdec765c95db16bdee05b078b626bfb16bab36a02`（150 条）
- 接入：火山方舟 Ark OpenAI 兼容接口；实际使用 `backend/.env` 中的 `ARK_MODEL` 接入点和密钥，不在报告中保存或输出密钥。
- 评审：独立评审 Prompt `r6.2`，temperature 0；运行摘要保存 Prompt、模型、Planner、工具和测试集的组件哈希。
- 新的独立评审 Prompt 为 `r6.3`，加入了“实际产物核验规则”；旧基线仍按其运行时的 `r6.2` 标记，重评时保留旧结果并另存新评结果，不覆盖历史记录。
- 为避免前一条用例的学习经验改变后一条用例，本轮在空白临时 SQLite 库运行，并关闭记忆/经验抽取；这组基线衡量固定初始状态下的回答能力。
- `design` 场景目前由 Runner 标记 blocked，不计入质量分。当前 12 条教师设计场景需先完成 Harness 接线。

## 初始化与复跑

在 `backend` 目录使用项目虚拟环境：

```powershell
.\.venv\Scripts\python.exe scripts\init_eval_baseline_db.py
$env:DATABASE_URL = 'sqlite+aiosqlite:///./data/r6_eval/baseline_frozen.sqlite3'
$env:CHECKPOINTER_BACKEND = 'sqlite'
$env:MEMORY_EXTRACTION_ENABLED = 'false'
$env:EXPERIENCE_EXTRACTION_ENABLED = 'false'
$env:STUDENT_MEMORY_ENABLED = 'false'
.\.venv\Scripts\python.exe -m evaluation.runner --mode real --output data/r6_eval/baseline_ark_150_run1_2026-12-07.json
```

第二次重复运行前用 `scripts\init_eval_baseline_db.py --reset` 重置这份专用 SQLite 库，使用不同的输出文件名，例如 `baseline_ark_150_run2_2026-12-07.json`。这样两次运行共享同一测试集、模型接入点、Prompt/工具版本和空白起始状态，同时保留独立原始记录。

## 结果记录

每条结果包括原始回答、实际计划、逐项规则报告、独立评审的七维分数与理由、失败标签、工具调用、模型调用数、token、耗时和运行模型信息。完整运行摘要写入指定 JSON；数据库为该次运行单独建立的临时评测 SQLite。

## 首轮真实基线（2026-12-07）

正式全量结果：`backend/data/r6_eval/baseline_ark_150_run1_2026-12-07.json`。题库版本为 `1aa4ec69ab62ff925e54c66cdec765c95db16bdee05b078b626bfb16bab36a02`，方舟接入模型端点为 `ep-m-20261202122217-c92sl`，评审模型温度为 0，评审 Prompt 为 `r6.2`。运行记录包含提示词、模型、Planner、工具、经验规则及测试集的版本哈希。

- 150 条中 114 条任务完成、24 条失败、12 条 blocked；12 条均为 `TM-009` 至 `TM-020`，因当前 Runner 尚未接通教师设计场景。
- 已评分的 114 条中，独立评审均分 89.10，中位数 92；138 条可执行用例的规则分均分 66.80。二者口径不同，规则分主要用于定位规则缺陷，不能直接当作回答质量结论。
- 24 条失败中 23 条为 API 错误，1 条超时；失败回答可能缺失。应先查明 API 错误具体原因，再决定是否把失败率作为产品质量结论。
- 138 条可执行用例的端到端耗时中位数约 13.84 秒，均值约 20.92 秒；最长约 1044.84 秒，均值受异常长任务影响。结果逐条记录 token、模型调用、工具调用和耗时。

之前关于 `KT-017` 已在冻结条件下重复两次的表述不准确：其中一次不满足冻结条件，不作为受控重复证据。冻结配置下的三条 smoke 结果仍保存在 `baseline_ark_smoke_frozen_2026-12-07.json`，但仅作链路检查。全量首轮完成后，选择 `CO-001`、`CO-004`、`KT-017`、`PD-011`、`TM-008` 做了第二次受控复跑；这组覆盖正常表现、首轮 API 失败、预算边界及教师设计任务。复跑文件为 `baseline_ark_repeat5_run2_2026-12-07.json`，只与首轮同 ID 用例比较，不代表第二次全量基线。对照结果：`CO-004` 首轮 API 失败、复跑成功（规则 13→94）；`CO-001` 规则 83→81、评审 100→80；`KT-017` 规则 100→87、评审均为 100；`PD-011` 规则两次均为 57、评审均为 100；`TM-008` 规则 82→76、评审均为 100。相同端点与版本不保证生成完全相同的输出；模型评审分也有波动，分数应结合原回答和失败细节阅读。

```powershell
python -m evaluation.runner --mode real --case-id CO-001 --case-id CO-004 --case-id KT-017 --case-id PD-011 --case-id TM-008 --output data/r6_eval/baseline_ark_repeat5_run2_2026-12-07.json
```

每轮前运行 `scripts\init_eval_baseline_db.py --reset`，并设置上方列出的隔离 SQLite 与关闭记忆环境变量。每次输出 JSON 独立保存，切勿覆盖首轮结果。API 失败重跑时也要保留首轮失败，不以成功重跑覆盖原始记录。首轮 JSON 记录了失败状态和 `stop_reason`，但没有保留模型调用的详细错误文本，因此不能从该轮数据确认 23 条 API 错误的具体原因；Runner 已补充导出 `task_error`，后续运行会包含该字段。

所有新增用例的 `review_status` 仍为 `pending`。教师设计场景被阻塞，其他用例也尚未全部由教师复核；模型评分和规则分只作为初步证据，不能替代专业人工审查。

## 第 2 轮的受控诊断与测试

第 3 轮使用单独的 `round3_diagnostics_2026-12-07.sqlite3`，先直接执行检索工具，未调用真实模型。命令、诊断字段和局限见 [第 3 轮运行与证据说明](AGENT_ROUND3_PROVENANCE.md)。脚本 `scripts/diagnose_round3_knowledge.py` 固定隔离连接，按时间戳独立创建 JSON；禁止据此推断生产覆盖率。最终相关测试为 200 项通过。Harness 新增 `knowledge_trace`、`citation_audit`，仅作附加诊断，不改变 judge/rules 分数；沿 task_id/tool_call_id 找工具返回，再用 model_call_id 对照第 2 轮 Provider 结果。

本轮结果与限制见 [Ark 调用可靠性记录](AGENT_ROUND2_RELIABILITY.md)。不要重跑上面的 150 条命令来做本轮诊断；只选择代表性历史失败用例，并使用新的数据库和输出名。

以下是本轮已执行的真实命令（重复运行时更换文件名，保留既有记录）：

```powershell
# 从 backend 目录执行，仅初始化新评测库；不要 reset 首轮库。
.\.venv\Scripts\python.exe scripts\init_eval_baseline_db.py --database-name round2_diagnostics_2026-12-07.sqlite3
$env:DATABASE_URL = 'sqlite+aiosqlite:///./data/r6_eval/round2_diagnostics_2026-12-07.sqlite3'
$env:CHECKPOINTER_BACKEND = 'sqlite'
$env:MEMORY_EXTRACTION_ENABLED = 'false'
$env:EXPERIENCE_EXTRACTION_ENABLED = 'false'
$env:STUDENT_MEMORY_ENABLED = 'false'
.\.venv\Scripts\python.exe -m evaluation.runner --mode real --case-id CO-004 --no-judge --output data/r6_eval/round2_ark_CO004_2026-12-07.json
```

模拟与相关回归测试不调用真实模型。原讨论测试需要空白 SQLite schema，先初始化独立测试库：

```powershell
.\.venv\Scripts\python.exe scripts\init_eval_baseline_db.py --database-name round2_unit_tests.sqlite3
$env:DATABASE_URL = 'sqlite+aiosqlite:///./data/r6_eval/round2_unit_tests.sqlite3'
# 保持上方 SQLite checkpointer 与关闭记忆的环境变量。
.\.venv\Scripts\python.exe -m pytest tests/test_model_deepseek_diagnostics.py tests/test_model_registry.py tests/test_eval_harness.py tests/test_eval_report.py tests/test_eval_judge.py tests/test_discussion.py -q --junitxml=data/r6_eval/round2_tests_2026-12-07.xml
```

当前结果为 78 项通过。新增 `model_diagnostics` 导出每次尝试；失败任务及未恢复的 Provider 失败不送回答质量评分。查看 `operational_failure_reason`、`operational_failed` 和调用恢复/失败数，不能把综合 `failed` 数直接当成 API 失败数。原评分 Prompt `r6.3`、题库和规则保持不变。
