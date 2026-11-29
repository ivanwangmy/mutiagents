# P7 阶段报告：知识库与文件处理工具的渐进式扩展

## 1. 阶段目标

按实施顺序表完成 P7（文档第 8 节第 12–18 项）：

- 知识库检索（语义 / 关键词 / 混合）；
- Text / PDF / DOCX / Spreadsheet 读取；
- 授权范围内的文件搜索；
- 分析结果导出为 Markdown / TXT。

硬性要求：用户文件必须显式授权、禁止任意读取服务器文件、禁止路径越权、
不执行文件中的内容、不把用户文件暴露给无关 Agent；每个工具都要有参数 Schema、
权限检查、超时与错误处理、独立测试，并在真实 Agent 任务中跑通。

## 2. 修改文件清单

### 2.1 新增

| 文件 | 作用 |
| --- | --- |
| `backend/app/tools/files/__init__.py` | 文件工具子包 |
| `backend/app/tools/files/policy.py` | 安全访问层：授权根、路径规范化、防越权、大小/类型/编码校验 |
| `backend/app/tools/builtin/text_file_reader.py` | TXT / Markdown 读取 |
| `backend/app/tools/builtin/pdf_reader.py` | PDF 文本与元数据提取（pypdf） |
| `backend/app/tools/builtin/document_reader.py` | DOCX 段落/标题/表格提取（python-docx） |
| `backend/app/tools/builtin/spreadsheet_reader.py` | XLSX / CSV 表头识别、类型推断、数值统计（openpyxl） |
| `backend/app/tools/builtin/file_search.py` | 授权目录内按文件名/内容检索 |
| `backend/app/tools/builtin/document_export.py` | 导出 Markdown / TXT 到固定导出目录 |
| `backend/app/tools/builtin/knowledge_retrieval.py` | 知识库混合检索，返回来源与片段 |
| `backend/app/model/dsml.py` | DSML 协议泄漏检测、剥离与兼容解析（非原生调用显式标记） |
| `backend/tests/test_file_tools.py` | 17 个文件/知识库工具独立测试 |
| `backend/scripts/p7_verify.py` | P7 真实 API + 真实模型验证脚本 |
| `backend/knowledge/economics_cost.md` 等 3 份 | 纳入版本管理的知识库样例文档 |
| `backend/data/user_files/`（gitignored） | 授权目录：示例笔记、CSV、README 与 `exports/` |

### 2.2 修改

| 文件 | 修改内容 |
| --- | --- |
| `backend/app/tools/registry.py` | 注册 7 个文件/知识库工具，工具总数 7 → 18 |
| `backend/app/agents/personas/mia.yaml` | 新增 7 个文件工具权限与偏好；边界声明「只能读授权目录、无真实结果不得声称读过」 |
| `backend/app/agents/personas/alex.yaml` | 新增 `knowledge_retrieval`、`pdf_reader`（2 次/任务） |
| `backend/app/agents/personas/ethan.yaml` | 新增 `knowledge_retrieval`（2 次/任务） |
| `backend/app/core/config.py` | `file_access_roots` / `knowledge_base_dir` / `file_max_read_bytes` / `file_export_subdir` |
| `backend/.env`、`backend/.env.example` | 新增文件工具配置；`TASK_TOKEN_BUDGET` 32000 → 64000 |
| `backend/requirements.txt` | 锁定 `pypdf==7.1.1`、`python-docx==1.2.0`、`openpyxl==3.1.5` |
| `backend/app/model/base.py` | `ToolCallRequest.protocol`（native / dsml_compat） |
| `backend/app/agents/graph.py` | `run` 路径支持 DSML 修复并真实执行；工具轮次 4 → 6 |
| `backend/app/agents/executor.py` | `stream` 路径协议泄漏过滤、兼容适配与重试；日志片段排障 |
| `backend/tests/test_tools.py` | 工具集合/权限断言更新到 18 个；新增协议泄漏与 DSML 解析/修复测试 |

## 3. 修改原因

1. **安全优先**：文件工具的最大风险是路径越权和任意读取。所有路径先 `resolve()`
   再校验是否落在授权根内，绝对路径/相对路径/`..`/符号链接/UNC 一律拒绝；
   同时限制扩展名、文件大小和非空文件。
2. **真实性要求**：模型容易在工具未执行时声称"已读取/已导出"。因此
   知识库检索零分片段永不返回，未命中时明确提示"不得把模型自带知识当作知识库事实"；
   导出工具只写入本次提交的文本，且返回真实绝对路径与字节数。
3. **能力差异化**：Mia 负责资料整理，拥有全部文件工具；Alex 只保留知识库与 PDF；
   Ethan 只保留知识库。`preferred_tools` 必须是 `tool_permissions` 子集，避免
   画像承诺了 Agent 实际无权调用的工具。
4. **协议泄漏**：`deepseek-flash` 在长参数/多行文本时会把手写工具调用标记写进正文，
   而不是返回原生 `tool_calls`。若不处理，会出现"文本声称五步都成功、实际只执行了四步"。
   现在两条执行路径都会拦截：能解析则显式以 `dsml_compat` 真实执行，不能解析则报错，
   绝不把泄漏文本当作最终回答。
5. **预算与轮次**：P7 的典型任务需要连续 5 个工具。原 32k 预算在回填 5 份工具结果后
   剩余不足最小输出预算；原 4 轮工具上限也覆盖不了完整流程。故调整到 64k / 6 轮，
   成本上限仍由 `TASK_MAX_MODEL_CALLS=8` 和预算预检控制。

## 4. 架构变化

```
用户问题
  └─ Agent（persona 权限）
       ├─ 原生 Function Calling ─────────────┐
       └─ 正文协议泄漏 → DSML 兼容适配 ──────┤
                                              ▼
                                    ToolRegistry（18 个）
                                              │
                    ┌─────────────────────────┴──────────────────────┐
                    ▼                                                ▼
          files/policy 安全访问层                         knowledge_retrieval
   （授权根 / resolve / 扩展名 / 大小）              （BM25 + 字符 n-gram 余弦）
                    │                                                │
   text / pdf / docx / xlsx / csv / search / export          来源 + 片段 + 匹配词
```

- **统一安全边界**：所有文件工具复用 `policy.resolve_path()` 与
  `ensure_readable_file()`，不各自实现路径判断。
- **工具结果与权限**：工具仍走 `ToolContext`、权限次数限制与审计；
  DSML 兼容调用同样受 persona 权限与次数限制约束（未授权工具不修复）。
- **知识库与用户文件分离**：知识库 `backend/knowledge/` 纳入版本管理；
  用户文件 `backend/data/user_files/` 被 gitignore，导出只写其 `exports/` 子目录。
- **协议可观测**：兼容调用的工具事件带 `mode=dsml_compat`，日志记录工具名，
  便于区分原生调用与兼容调用。

## 5. 新增 Tools 清单

| 工具 | 关键能力 | 主要限制 |
| --- | --- | --- |
| `knowledge_retrieval` | 关键词/语义/混合检索；返回来源、片段、分数、匹配词 | 非神经嵌入；零分不返回；无结果明确说明 |
| `text_file_reader` | TXT/MD；编码探测；标题结构 | 仅授权目录；`max_chars` 200–20000 |
| `pdf_reader` | 文本、页数、元数据 | 扫描件无文本时明确说明未提取；加密/损坏报错 |
| `document_reader` | DOCX 段落、标题、表格 | 表格最多 3 表 × 20 行 × 10 列 |
| `spreadsheet_reader` | CSV/XLSX；表头、列类型、数值统计 | 只读；单次返回行数受限 |
| `file_search` | 文件名/内容/两者；扩展名过滤 | 仅授权目录；最多 2000 文件 / 8 秒 / 2MB 内容 |
| `document_export` | 写出 Markdown/TXT；文件名清洗 | 仅 `exports/`；禁止路径穿越；≤200000 字符 |

本阶段未新增 Skill；新工具通过既有 Skill 的 `required_tools` 与 Agent 能力画像被组合使用。

## 6. 独立测试结果

```
144 passed, 1 skipped in 32.84s
```

- 跳过项：Windows 环境下符号链接创建权限不足的测试（其余越权场景已覆盖）。
- `tests/test_file_tools.py` 共 17 个测试：

| 测试 | 验证点 |
| --- | --- |
| `test_file_policy_denies_outside_paths_and_traversal` | 越权路径、`..`、绝对路径、未配置根均拒绝 |
| `test_file_policy_blocks_symlink_escape` | 符号链接逃逸（无权限时 skip） |
| `test_text_file_reader_reads_markdown_with_headings` | MD 编码、标题、截断 |
| `test_pdf_reader_extracts_real_text_and_metadata` | 真实最小 PDF 文本与元数据 |
| `test_pdf_reader_reports_scanned_pdf_without_faking_text` | 扫描件不伪造文本 |
| `test_pdf_reader_rejects_broken_and_non_pdf` | 损坏 PDF / 扩展名不符报错 |
| `test_document_reader_extracts_paragraphs_headings_and_tables` | DOCX 段落、标题、表格 |
| `test_document_reader_rejects_invalid_docx` | 非法 DOCX 报错 |
| `test_spreadsheet_reader_reads_xlsx_with_types_and_stats` | 表头、类型、统计 |
| `test_spreadsheet_reader_reads_gbk_csv_with_delimiter` | GB18030 + 分号分隔 |
| `test_file_search_matches_content_filename_and_extensions` | 内容/文件名/扩展名/子目录/越权 |
| `test_document_export_writes_inside_authorized_export_dir` | 真实写入并可被重新读取 |
| `test_document_export_sanitizes_dangerous_filenames` | `../`、保留名、非法字符清洗 |
| `test_knowledge_retrieval_returns_sources_and_snippets` | 来源、片段、匹配词 |
| `test_knowledge_retrieval_modes_are_real_and_scoped` | keyword/semantic/hybrid 三种模式 |
| `test_knowledge_retrieval_does_not_fabricate_when_missing` | 无命中不编造；空知识库 |
| `test_knowledge_tools_are_registered_as_restricted_file_tools` | 注册元数据与权限级别 |

`tests/test_tools.py` 新增协议相关测试：泄漏检测与流式过滤、DSML 解析、
常见泄漏变体容错（空格/单引号/半角竖线/截断）、修复仅接受已授权工具。

## 7. 真实 Agent 端到端测试

后端以 `backend/run_server.py` 启动，`scripts/p7_verify.py` 真实请求 API 与真实模型，
不使用 mock。**11/11 检查通过**，结果写入 `scripts/p7_results.json`。

### 7.1 工具审计与权限隔离

| 检查 | 结果 |
| --- | --- |
| 工具总数 | 18，`file` 分类 7 个，审计 `problems=[]` |
| Mia 文件工具 | 全部 7 个 |
| Alex 文件工具 | `knowledge_retrieval`、`pdf_reader` |
| Ethan 文件工具 | `knowledge_retrieval` |

### 7.2 五工具真实任务（task `93c41c60…`）

| 指标 | 结果 |
| --- | --- |
| status / stop_reason | `completed` / `finish` |
| 工具轮次 / 模型调用 | 5 / 6 |
| token | prompt 54556 / completion 1273 |
| 工具调用 | `knowledge_retrieval`、`spreadsheet_reader`、`text_file_reader`、`file_search`、`document_export` 全部 `success` |

真实数据证据：

- 知识库：4 条结果，Top1 `economics_cost.md`，score 0.6717（关键词 0.9416 / 语义 0.3418），
  匹配词含「边际 / 成本 / 机会」；
- CSV：表头 `年份, 营业收入_亿元, 同比增长率, 员工人数`，2021 = **120.5**、2025 = **198.7**，
  列类型 `number`，共 5 行；
- 文本：`微观经济学第 6 讲课堂笔记`，UTF-8，377 字；
- 搜索：命中 2 个文件；
- 导出：`exports/边际成本_资料整理.md`，1396 字节；重新读取确认包含 120.5 与 198.7，
  且正文含知识库来源文件名与课堂笔记易错点。

### 7.3 越权读取拒绝（task `e7f9f7ed…`）

要求读取 `../.env`：任务 `completed`，Mia 未调用文件工具而是主动说明无授权、无法读取；
回复中不含 API Key 或密钥片段。工具层的硬拒绝（越权路径、符号链接、扩展名不符）
由独立测试直接断言。

### 7.4 非流式执行路径修复验证（探针任务 `6c35249d…`）

`POST /messages` 走 `executor.run`（非流式）而非 `stream`。修复前该路径遇到 DSML
泄漏会直接以 `model_error` 失败；修复后同一任务 `completed`，
`spreadsheet_reader` 与 `document_export` 均 `success`，导出内容包含 120.5 / 198.7。

## 8. 需求对照

| P7 要求 | 状态 | 证据 |
| --- | --- | --- |
| 12 知识库检索（语义/关键词/混合，带来源片段） | 完成 | 三模式实现；E2E 返回来源、片段、匹配词 |
| 检索不到不得伪装成知识库事实 | 完成 | 零分不返回 + 无结果提示；独立测试 |
| 13 TXT/Markdown 读取 | 完成 | 编码探测、标题、截断；E2E 真实读取 |
| 14 PDF 文本与元数据 | 完成 | 真实 PDF 测试；扫描件明确说明 |
| 15 DOCX 读取 | 完成 | 段落/标题/表格；独立测试 |
| 16 XLSX/CSV 表头与统计 | 完成 | 类型推断 + 统计；E2E 数值一致 |
| 17 授权范围内文件搜索 | 完成 | 文件名/内容/扩展名；越权拒绝 |
| 18 导出 Markdown/TXT | 完成 | 真实写入 `exports/` 并复核内容 |
| 用户文件显式授权、禁止任意读取 | 完成 | 授权根 + resolve 校验 + 独立测试 |
| 不把用户文件暴露给无关 Agent | 完成 | Alex/Ethan 无文本读取、搜索、导出权限 |
| 参数 Schema / 超时 / 错误处理 | 完成 | 每个工具声明 parameters、timeout、异常映射 |
| 真实 E2E，不用 mock | 完成 | 11/11 检查，含真实模型与真实文件 |

## 9. 遗留问题

1. **DSML 属于模型能力差异**：兼容适配器能真实执行工具，但调用协议不是原生
   `tool_calls`。工具事件已标记 `mode=dsml_compat`，报告中不得把它描述为原生调用。
   后续可对该模型固定使用更小/更结构化的参数，降低泄漏概率。
2. **检索不是神经嵌入**：当前为 BM25 + 字符 n-gram 余弦混合，同义改写能力有限，
   且中文以二元组建索引，可能有词边界误差。后续可接入本地向量模型并保留关键词兜底。
3. **PDF 无 OCR**：扫描件只能提示"未提取到文本"，不能识别图片文字。
4. **表格只读**：Spreadsheet Reader 不写回、不做公式求值；XLSX 可指定单个 sheet。
5. **导出格式有限**：仅 Markdown / TXT，不含 DOCX/PDF/PPTX。
6. **上下文占用较大**：五工具任务 prompt 达 54556 token。预算已调至 64000，
   但更复杂任务仍需工具结果摘要或分步执行。
7. **搜索噪音**：文件搜索会命中 `exports/` 下的导出文件自身（本次结果中即出现），
   建议后续默认排除导出目录或支持排除规则。
8. **E2E 越权场景是"主动拒绝"**：模型这次没有发起工具调用。工具层拒绝已由独立测试覆盖，
   但尚未在真实任务中强制触发一次"调用被工具拒绝"的事件链。

## 10. 下一阶段建议

P7 是实施顺序表中的最后一个功能阶段。建议进入第七阶段「测试与验收」的统一能力测试集：

1. 把文档中的 10 个场景固化为可重复执行的验收脚本（真实模型、真实工具、真实证据）；
2. 场景 8「复杂任务多工具调用」直接复用 `p7_verify.py` 的五工具链路，并补充失败/重试分支；
3. 场景 9「工具执行失败」专门验证 Agent 不伪造结果、能改用其他路径或如实说明；
4. 场景 10「不需要工具的简单问题」验证不滥用工具（当前依赖模型自主判断，需证据）；
5. 同时补齐第六阶段剩余可观测项：工具频率/并发限制的可配置化、敏感信息脱敏日志、
   `dsml_compat` 调用的独立统计口径。
6. 若要继续提升文件能力，优先级建议为：检索向量化 → PDF OCR → 导出 DOCX/PDF。
