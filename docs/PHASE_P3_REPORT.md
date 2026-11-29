# 第三阶段报告：B 类网络信息检索工具

日期：2026-11-23
范围：`prompt/tool与skill优化.md` 第二阶段 B 类工具（Web Search、Web Page Reader、Academic Search、Citation Verification、Source Comparison）

## 1. 总体结果

| 项目 | 结果 |
| --- | --- |
| 新增工具 | 5 个（web_search、web_page_reader、academic_search、citation_verification、source_comparison） |
| 工具总数 | 11 |
| 单元测试 | 97 passed（上一阶段 79 + 本阶段 18） |
| 真实接口审计 | `/api/tools/audit` 返回 `ok=true`、`problems=[]`、`warnings=[]` |
| 真实模型端到端 | Alex 任务 `983f4a47-6b78-4888-9700-02b3b9ff219a` 完成，2 次 web_search 均成功 |

## 2. 工具实现

### 2.1 web_common（共享网络层）

文件：`backend/app/tools/builtin/web_common.py`

- 仅允许 http/https，拒绝 `file://` 等协议。
- SSRF 防护：拒绝 localhost、`*.internal`、`*.local`、`.localhost`，并对域名做 DNS 解析，逐 IP 检查是否落在显式内网/保留网段（10/8、172.16/12、192.168/16、127/8、169.254/16、100.64/10、::1、fc00::/7 等）。
- 手动处理重定向（最多 3 跳），每一跳都重新做安全校验，避免绕过检查。
- 流式读取并限制响应体大小，超限标记 `truncated`。
- 按 Content-Type 或 `<meta charset>` 解码，兼容 GBK 等中文编码。

### 2.2 Web Search（P3-1）

文件：`backend/app/tools/builtin/web_search.py`

- 真实调用 DuckDuckGo HTML 版（`https://html.duckduckgo.com/html/`）。
- 支持单关键词 `query` 与多关键词 `queries`（最多 3 个），`max_results` 1-10，总结果上限 10。
- 标准库 `html.parser` 解析标题、链接、摘要、时间；还原 DuckDuckGo `uddg` 跳转链接。
- 返回按来源域名统计的 `by_source`，URL 去重。
- 失败处理：单关键词失败写入 `errors`；全部失败抛真实错误；无结果返回 `no_results=true`，不伪造条目；识别反爬拦截页并如实报错。

### 2.3 Web Page Reader（P3-2）

文件：`backend/app/tools/builtin/web_page_reader.py`

- 抓取 http/https 网页，提取标题、meta 描述、发布时间（article:published_time、citation_publication_date、`<time datetime>` 等）、正文段落与链接。
- 正文启发式：跳过 script/style/nav/header/footer/aside/iframe/form 等块，按 block 标签分段；正文过短时回退到全文文本。
- 链接转为绝对地址，过滤 `javascript:`、`mailto:`、锚点并去重。
- 非 HTML/纯文本 Content-Type（如 PDF）明确报错，不返回空壳结果。
- `max_chars` 500-8000，超出标记 `truncated`。

### 2.4 Academic Search（P3-3）

文件：`backend/app/tools/builtin/academic_search.py`

- Crossref 主源（JSON）+ arXiv 备源（Atom XML，标准库 `xml.etree.ElementTree` 解析）。
- 返回标题、作者、年份、摘要、DOI、链接、期刊/来源、类型。
- 按 DOI 与规范化标题合并去重，保留多来源标记 `sources`。
- 支持 `year_from` 过滤与 `sources` 限定；单一来源失败降级并写入 `errors`，全部失败才报错。
- 请求带合法 User-Agent，仅使用公开接口。

### 2.5 Citation Verification（P3-4）

文件：`backend/app/tools/builtin/citation_verification.py`

- DOI 模式：规范化 `https://doi.org/`、`doi:` 等前缀，调用 Crossref 精确查询；404 返回 `not_found`。
- 标题模式：Crossref 书目检索后取最接近记录；标题相似度低于阈值时返回 `not_found`，只给出候选 `suggestions`，不冒充命中。
- 逐字段比对标题（字符相似度 + 词集合重叠）、作者（姓氏匹配）、年份，输出 `mismatches` 与 `checked_fields`。
- 状态严格区分 `verified` / `mismatch` / `not_found`，并在 `note` 中说明元数据核验不等于内容正确。
- 不编造论文、作者或 DOI：数据库中查不到即返回未找到。

### 2.6 Source Comparison（P3-5）

文件：`backend/app/tools/builtin/source_comparison.py`

- 输入 2-5 个来源（标题、链接、正文、发布时间、可选显式声明）。
- 输出每个来源的域名权威性画像、发布时间与过时标记（距今 ≥3 年）、可靠性评分与理由。
- 句子粗分为 statement / opinion / speculation，并给出观点与推测示例。
- 冲突检测：显式 `claims` 同键不同值；正文中同单位数值差异超过 5%。
- 明确声明这是确定性对比，不判断哪一方正确，不把未证实内容写成事实。

## 3. 权限配置

| Agent | 网络类工具 |
| --- | --- |
| Alex（教师） | web_search、academic_search、citation_verification |
| Mia（助教） | web_search、web_page_reader |
| Ethan（学生） | web_search、source_comparison |

工具权限仍以 persona YAML 的 `tool_permissions` 为唯一来源，未授权工具不会下发给模型。

## 4. 安全约束落实情况

- 所有抓取工具共用 `web_common` 的协议白名单、SSRF 校验、重定向逐跳校验、超时与大小限制。
- 工具注册强校验分类、风险等级、安全等级、版本、权限声明与参数 Schema。
- 网络检索失败、无结果、内容不可读均返回真实状态，未出现伪造结果或空壳成功。
- 所有网络工具声明为 `security_level=restricted`，`source_comparison` 为纯本地计算 `safe`。

## 5. 验证记录

### 5.1 单元测试

```
97 passed, 19 warnings in 21.92s
```

本阶段新增 18 个测试，覆盖：

- DuckDuckGo HTML 解析（含嵌套标签、字符实体、跳转链接还原）。
- SSRF 拦截（file、localhost、127.0.0.1、10/8、192.168/16、::1、metadata.internal）。
- 网页正文/标题/时间/链接提取与导航广告剔除。
- Crossref JSON 与 arXiv Atom 解析。
- DOI 规范化、标题相似度、字段不一致检测。
- 来源画像、过时标记、显式声明冲突与数值冲突。
- 5 个工具的真实网络调用（网络不可用时 skip，不伪造通过）。

### 5.2 真实 API

`GET /api/tools/audit`：

```json
{"ok":true,"tool_count":11,"by_category":{"web":["academic_search","citation_verification","source_comparison","web_page_reader","web_search"],"math":["calculator","unit_converter"],"datetime":["datetime"],"data":["python_sandbox","statistics","data_visualization"]},"problems":[],"warnings":[]}
```

`GET /api/tools` 中 5 个新工具的 `allowed_agents` 与 persona 配置一致。

### 5.3 真实模型端到端

- 对话：`cbea444f-4309-4e00-94b3-316c5a9af0c3`
- 任务：`983f4a47-6b78-4888-9700-02b3b9ff219a`，状态 `completed`
- 工具调用：2 次 `web_search` 均 `success`，耗时 1863ms / 3011ms
- 结果：模型基于真实搜索摘要给出带来源域名的要点（moe.gov.cn、gov.cn 等），未使用记忆内容代替检索

## 6. 已知限制

- DuckDuckGo HTML 版可能触发反爬限制或临时不可用，工具会如实报错，不会返回伪造结果。
- arXiv 以英文文献为主，中文检索可能返回 0 条；中文文献需后续接入 CNKI 等合规来源。
- 引用核验目前只覆盖 Crossref，未覆盖所有中文数据库与图书。
- 网页读取为静态 HTML 解析，依赖 JavaScript 渲染的页面可能提取不到正文。
- 来源对比的可靠性评分与句子分类是启发式规则，只用于提示，不构成事实判定。
- 所有网络工具依赖实际网络连通性，离线环境下会返回真实错误。

## 7. 阶段结论

B 类 5 个网络信息检索工具已全部实现、注册、授权并通过离线与真实网络测试；工具审计无问题、无告警；真实模型可自主调用并返回带来源的结果。按计划在此停止，不进入下一阶段（Skill 能力体系扩展）。
