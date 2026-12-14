# PROJECT_MD_CLEANUP_AUDIT.md

> 审计阶段：第一阶段只读盘点。**未删除、未修改任何文件**。本文件是待确认清单，不是执行记录。
> 扫描范围：`multi-agent-classroom`，排除 `node_modules`、`.venv`、`frontend/dist`、`.pytest_cache`。
> 结果：**81 个 MD 文件，合计约 2,005,944 字节（1.91 MB）**。注意：本文档及另外四份第一阶段交付文档为新增文件，未计入本次盘点。

---

## 1. 分类汇总

| 分类 | 数量 | 处理倾向 |
|---|---:|---|
| README / 项目说明 | 2 | 保留 |
| PRD / 产品设计 | 2 | 保留 |
| 架构 / 数据库设计 | 10 | 保留 |
| Agent 核心配置（运行时） | 5 | 必须保留 |
| 部署 / 安全文档 | 2 | 保留（其一需修订） |
| 阶段性验收报告 | 23 | 评估：多数归档 |
| 临时测试报告 | 3 | 评估：2 个可删除 |
| 已失效开发计划 | 5 | 归档 |
| 测试用例 / 提示词 | 10 | 保留 |
| 当前使用开发文档 | 8 | 保留 |
| 其他（运行时知识/评测数据/专项审计） | 11 | 保留 |
| **合计** | **81** | |

字节集中度：4 份 `*_ALL_OUTPUTS.md` + `TEACHING_INTERACTION_REAL_OUTPUTS.md` 合计约 1,268,615 字节，**占总量的 63.2%**；`docs/` 目录占 95.7%。

---

## 2. 完整文件清单（路径 / 大小 / 分类 / 判断）

### 2.1 根目录与前端（3）

| 路径 | 字节 | 分类 | 判断 |
|---|---:|---|---|
| `README.md` | 5,648 | 项目说明 | 保留（文档入口，引用 10 份 docs） |
| `DEMO_ACCOUNTS.md` | 1,529 | 部署/安全 | 保留但需修订：含明文密码、零引用、与"账号简化"强相关 |
| `frontend/README.md` | 1,278 | 项目说明 | 归档：Vite 模板默认内容，与本项目无关 |

### 2.2 后端运行时文件（9）

| 路径 | 字节 | 判断 |
|---|---:|---|
| `backend/app/agents/prompts/_protocol.md` | 2,399 | **必须保留**，`registry.py:18` 运行时硬加载 |
| `backend/app/agents/prompts/alex.md` | 4,570 | **必须保留**，`{agent_id}.md` 动态加载 |
| `backend/app/agents/prompts/mia.md` | 13,223 | **必须保留**，运行时加载 |
| `backend/app/agents/prompts/ethan.md` | 4,296 | **必须保留**，运行时加载 |
| `backend/knowledge/ai_agent.md` | 1,752 | 保留：运行时知识检索数据源 |
| `backend/knowledge/digital_economy.md` | 1,588 | 保留：同上 |
| `backend/knowledge/economics_cost.md` | 1,820 | 保留：`p7_verify.py:295` 内容校验 |
| `backend/data/r6_eval/s5_smoke_report.md` | 1,002 | **建议删除**：1 条 mock 冒烟输出，gitignored、零引用 |
| `backend/data/user_files/README.md` | 467 | 保留：文件工具授权根目录说明（gitignored） |

### 2.3 `.trae/` IDE 规划文件（4，gitignore）

| 路径 | 字节 | 判断 |
|---|---:|---|
| `.trae/documents/course_mgmt_cleanup_plan.md` | 8,429 | 归档：核心提交已完成 |
| `.trae/specs/round9-ppt-live-classroom/spec.md` | 12,707 | 保留（已交付规格）或随 `.trae` 整体归档 |
| `.trae/specs/round9-ppt-live-classroom/review.md` | 3,404 | 归档：独立审查 PASS |
| `.trae/specs/round9-ppt-live-classroom/tasks.md` | 21,207 | 归档：任务状态全 completed |

> `.trae/` 为 IDE 私有规划目录且已 gitignore，建议**整体保留但不纳入项目文档体系**，不单独逐文件删除。

### 2.4 `docs/` 顶层核心文档（24）

必须保留（14）：`PRD.md`、`ARCHITECTURE.md`、`AGENT_ARCHITECTURE.md`、`DATABASE_DESIGN.md`、`DEPLOYMENT_GUIDE.md`、`TECH_STACK.md`、`USER_GUIDE.md`、`TOOL_CALLING.md`、`SKILL_SYSTEM.md`、`AGENT_PERSONALITY.md`（README 引用）、`TEACHING_PLANNER_SPEC.md`、`TEACHING_CONTEXT_SCHEMA.md`、`MULTI_AGENT_ORCHESTRATION_SPEC.md`、`COURSE_KNOWLEDGE_MODEL.md`。

建议保留（5）：`TEACHING_INTERACTION.md`、`ADAPTIVE_ROUTING.md`、`AGENT_QUALITY_STANDARD.md`、`AGENT_EVALUATION_SPEC.md`（`schema.py` 引用）、`AGENT_TEST_CASES.md`（121,977 字节，脚本生成、勿手工编辑）。

建议保留/视决策（3）：`AGENT_OUTPUT_QUALITY_CASES.md`、`AGENT_INTELLIGENCE_ARCHITECTURE.md`、`AGENT_MEMORY_EVOLUTION_SPEC.md`。

建议归档（2）：
- `TASK_LEVEL_CONTROL.md` — 文件内明确标注"已停用"，指向 `ADAPTIVE_ROUTING.md`。
- `AGENT_FIVE_ROUND_IMPROVEMENT_PLAN.md` — 五轮均已完成，状态段过时。

### 2.5 `docs/` 阶段性与原始输出报告（26）

**建议归档（保留证据，移入 `docs/archive/`，20 个）**：
`AGENT_BASELINE_DIAGNOSIS.md`、`AGENT_BASELINE_RUNBOOK.md`、`AGENT_EVALUATION_IMPLEMENTATION_REPORT.md`、`AGENT_INTELLIGENCE_2_ACCEPTANCE_REPORT.md`、`AGENT_MEMORY_EVOLUTION_REPORT.md`、`AGENT_PUBLICATION_FIX_ACCEPTANCE.md`、`AGENT_QUALITY_SPRINT_ACCEPTANCE.md`（被 `verify_quality_sprint_artifacts.py:20` 校验，**归档前需改脚本路径或保留软链**）、`AGENT_REGRESSION_REPORT.md`、`AGENT_ROUND2_RELIABILITY.md`、`AGENT_ROUND3_PROVENANCE.md`、`AGENT_ROUND4_DELIVERY.md`、`AGENT_ROUND5_ACCEPTANCE.md`、`AGENT_TEST_EVOLUTION_R8_REPORT.md`、`COURSE_KNOWLEDGE_IMPLEMENTATION_REPORT.md`、`PPT_SYNC_ACCEPTANCE_REPORT.md`、`PPT_SYNC_AUDIT.md`、`TEACHING_INTERACTION_REAL_ACCEPTANCE.md`、`TEACHING_PLANNER_IMPLEMENTATION_REPORT.md` 等。

**建议归档/压缩（原始输出附件，4 个，约 1.17 MB）**：
`AGENT_ROUND4_ALL_OUTPUTS.md`（423 KB）、`AGENT_ROUND5_ALL_OUTPUTS.md`（542 KB）、`AGENT_QUALITY_SPRINT_ALL_OUTPUTS.md`（221 KB）、`AGENT_PUBLICATION_FIX_ALL_OUTPUTS.md`（82 KB）、`TEACHING_INTERACTION_REAL_OUTPUTS.md`（13.7 KB）。
> 注意：这些文件由 `analyze_round4/5_results.py`、`analyze_quality_sprint.py`、`analyze_publication_fix.py`、`analyze_teaching_interaction.py`、`verify_quality_sprint_artifacts.py` 生成/校验。归档需同步调整脚本输出路径；若不改脚本，**仅保留在原地并接受体积**也是合理选择。

**建议删除（2 个，内容损坏且信息不可恢复）**：
- `AGENT_ROUND3_OUTPUT_QUALITY.md`（9 KB）— UTF-8 中文字节本身为 `?`（hex `3f`），不可读。
- `AGENT_TEMP_KNOWLEDGE_TEST.md`（10.6 KB）— 同样损坏。
> 两者被 `AGENT_ROUND3_PROVENANCE.md`、`AGENT_ROUND4_DELIVERY.md` 引用。删除前应在引用处改为"历史文件已归档/不可读"，或仅归档不删除。

### 2.6 `docs/audit/` 与 `docs/evaluation/`（6）

全部保留：`AGENT_EVALUATION_AUDIT.md`、`AGENT_INTELLIGENCE_AUDIT.md`、`AGENT_MEMORY_AUDIT.md`、`CURRENT_AGENT_CAPABILITY_MATRIX.md`、`KNOWLEDGE_SYSTEM_AUDIT.md`（五份是 `AGENT_INTELLIGENCE_ARCHITECTURE.md` 与 roadmap 的通配引用输入）、`docs/evaluation/teaching_interaction_20261207/README.md`。

### 2.7 `docs/test-case-prompts/`（9）

全部保留（1–9.md，共 31 KB）。git 提交 `ff16192` 明确"收录九轮提示词"，属用户要求保留的测试资产。

---

## 3. 引用关系

### 3.1 代码 → MD（强引用，删则出错）

- `backend/app/agents/registry.py:18,40,58,64` → `prompts/_protocol.md`、`prompts/{alex,mia,ethan}.md`（**运行时加载**）。
- `backend/evaluation/schema.py:3` → `docs/AGENT_EVALUATION_SPEC.md`（说明性）。
- `backend/scripts/r6_export_test_cases.py:18` → 写 `AGENT_TEST_CASES.md`。
- `backend/scripts/analyze_round4_results.py:109`、`analyze_round5_results.py:143`、`analyze_quality_sprint.py:115`、`analyze_publication_fix.py:102`、`analyze_teaching_interaction.py:67` → 写对应 `*_ALL_OUTPUTS.md`。
- `backend/scripts/verify_quality_sprint_artifacts.py:20` → 读 `AGENT_QUALITY_SPRINT_ACCEPTANCE.md` + `ALL_OUTPUTS.md`。
- `backend/scripts/p7_verify.py:295` → 校验 `knowledge/economics_cost.md` 内容。
- **断链**：`test_personality.py:4,148` 写 `docs/PERSONALITY_TEST_REPORT.md`（文件不存在）；`AGENT_ARCHITECTURE.md:71`、`TOOL_CALLING.md:145` 引用 `AGENT_IMPROVEMENT_REPORT.md`（不存在）。

### 3.2 MD → MD（主要链）

- `README.md` → 10 份核心 docs（PRD/ARCHITECTURE/DATABASE_DESIGN/TECH_STACK/USER_GUIDE/DEPLOYMENT_GUIDE/AGENT_ARCHITECTURE/AGENT_PERSONALITY/SKILL_SYSTEM/TOOL_CALLING）。
- 验收链：`AGENT_BASELINE_RUNBOOK` → ROUND5/ROUND4/ROUND2 报告；`ROUND5_ACCEPTANCE` → `ROUND5_ALL_OUTPUTS`；`PUBLICATION_FIX_ACCEPTANCE` → `PUBLICATION_FIX_ALL_OUTPUTS`；`QUALITY_SPRINT_ACCEPTANCE` → `QUALITY_SPRINT_ALL_OUTPUTS` + `ROUND5_ACCEPTANCE`。
- `TEACHING_INTERACTION.md` → `TEACHING_INTERACTION_REAL_ACCEPTANCE.md` → `TEACHING_INTERACTION_REAL_OUTPUTS.md` ↔ `docs/evaluation/…/README.md`。
- `PPT_SYNC_ACCEPTANCE_REPORT.md` ↔ `PPT_SYNC_AUDIT.md`（双向）。
- `AGENT_IMPLEMENTATION_ROADMAP.md` → `docs/audit/*`（通配）。

### 3.3 用户特别关注项

| 文件 | 引用结论 |
|---|---|
| `README.md` | 存在，但无代码/其他文档反向引用 |
| `DEMO_ACCOUNTS.md` | **零引用**，孤儿文件；但含演示账号与安全提示，有实用价值 |
| `EDUMAIS_DEMO_*.md`（根目录） | 全盘搜索确认不存在于项目内（工作区根目录另有同名文件，不在 `multi-agent-classroom` 内） |
| `docs/AGENT_PERSONALITY.md` | README:137 引用，保留 |

---

## 4. 处理建议（五类）

### A. 必须保留（35）

4 个运行时 prompts + 3 个运行时 knowledge + `README.md` + `docs/` 核心设计/规范/现行文档 20 余份 + `docs/audit/*`（5）+ `docs/test-case-prompts/*`（9）+ `docs/evaluation/…/README.md` + `backend/data/user_files/README.md`。

### B. 建议保留（历史证据，20）

各轮验收/实施报告、基线诊断与手册、PPT 同步审计、`DEMO_ACCOUNTS.md`（建议加 README 链接）、`AGENT_REGRESSION_REPORT.md`（被 roadmap 引用）。

### C. 建议合并/归档（体量优化）

- 四份大体积 `*_ALL_OUTPUTS.md` + `TEACHING_INTERACTION_REAL_OUTPUTS.md`：归档到 `docs/archive/raw-outputs/`，或保留 JSON 原始证据、把 MD 压成摘要。
- `ARCHITECTURE.md` + `AGENT_ARCHITECTURE.md`：章节部分重叠，可合并（低优先级，需同步 README 链接）。

### D. 可归档（不删除）

`TASK_LEVEL_CONTROL.md`、`AGENT_FIVE_ROUND_IMPROVEMENT_PLAN.md`、`AGENT_IMPLEMENTATION_ROADMAP.md`、`AGENT_REGRESSION_REPORT.md`、`.trae/` 全部。

### E. 建议删除（4，需确认后执行）

1. `backend/data/r6_eval/s5_smoke_report.md` — 一次性 mock 冒烟输出。
2. `docs/AGENT_ROUND3_OUTPUT_QUALITY.md` — 内容损坏不可读。
3. `docs/AGENT_TEMP_KNOWLEDGE_TEST.md` — 内容损坏不可读。
4. `docs/AGENT_ROUND3_PROVENANCE.md` — 仅指向损坏文件，若删除 2/3 则本报告失去意义（可选）。

> 删除 E 类前必须先修正引用方（§3.2），并确认 `verify_quality_sprint_artifacts.py` 等脚本路径。

---

## 5. 风险与原则

1. **运行时 MD 绝对不动**：4 个 prompts 由 registry 硬加载，删除直接导致服务启动失败。
2. **验收链有引用**：大量历史报告互相引用，单文件删除会造成断链；归档比删除更安全。
3. **脚本生成物需同步**：`*_ALL_OUTPUTS.md` 有 5 个脚本读写，移动路径必须改脚本。
4. **零引用 ≠ 无价值**：`DEMO_ACCOUNTS.md` 零引用但承载演示账号与安全警示，建议保留并提升可发现性。
5. **损坏文件不可恢复**：`AGENT_ROUND3_OUTPUT_QUALITY.md` 等中文已是 `?`，归档仅作占位，删除无信息损失。

**执行前提**：本清单需经确认后，才进入第二阶段批量归档/删除；在此之前不做任何文件变动。
