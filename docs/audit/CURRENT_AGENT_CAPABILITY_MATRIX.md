# CURRENT_AGENT_CAPABILITY_MATRIX — 三 Agent 真实能力矩阵

> 依据：`app/agents/personas/{alex,mia,ethan}.yaml`、`app/agents/prompts/*.md`、`app/agents/registry.py`、`app/tools/permissions.py`
> 判定原则：只有「运行时真实可执行」才算已实现；Prompt 里的文字描述单独标注为「仅提示词」。

---

## 1. 基础参数

| 项 | Alex | Mia | Ethan |
|---|---|---|---|
| 角色 | 教师 | 专业助教（学姐） | 学生 |
| 模型 | deepseek-flash | deepseek-flash | deepseek-flash |
| temperature | 0.35 | 0.5 | 0.75 |
| max_output_tokens | 1400 | 1000 | 900 |
| 记忆命名空间 | `agents/alex/memories` | `agents/mia/memories` | `agents/ethan/memories` |
| 独立 Prompt | `prompts/alex.md` | `prompts/mia.md` | `prompts/ethan.md` |
| 共同协议 | `prompts/_protocol.md`（拼接到每个 System Prompt） | 同左 | 同左 |

真实加载与校验：`agents/registry.py:32-70`；身份锁定 `registry.py:113-116`；能力画像渲染 `registry.py:119-146`。

---

## 2. 工具权限矩阵（真实注册的工具）

| 工具 | Alex | Mia | Ethan | 工具真实作用 |
|---|---|---|---|---|
| calculator | 3 | 2 | 3 | 四则/幂/取整等确定性计算 |
| datetime | 2 | 2 | 1 | 当前时间/日期差 |
| python_sandbox | 2 | 3 | 2 | AST 白名单 + 子进程沙箱执行 |
| statistics | 3 | 4 | 2 | 描述统计/相关/检验（真实计算） |
| data_visualization | 2 | 1 | — | 生成图表文件 |
| unit_converter | 2 | 2 | 2 | 单位换算 |
| web_search | 2 | 2 | 2 | 真实网络检索 |
| web_page_reader | — | 2 | — | 网页正文抽取 |
| academic_search | 2 | — | — | 学术检索 |
| citation_verification | 2 | — | — | 引用核验 |
| source_comparison | — | — | 2 | 多来源对比 |
| knowledge_retrieval | 2 | 2 | 2 | 本地 `knowledge/` 文档 BM25 检索 |
| major_knowledge_search | — | 8 | — | 培养方案/课程资料知识点检索（权限过滤） |
| learning_analytics_query | — | 6 | — | 真实学情统计（学生/班级） |
| text_file_reader / pdf_reader / document_reader / spreadsheet_reader | — | 2/2/2/2 | — | 授权目录文件读取 |
| file_search | — | 2 | — | 授权目录文件检索 |
| document_export | — | 1 | — | 导出 Markdown/CSV |
| use_skill | 6 | 6 | 6 | 加载并执行 Skill（含工具证据） |

权限真实生效位置：`tools/permissions.py:25-52`（未授权工具不会下发 schema）；执行期二次校验 `tools/base.py:44-76`。

> 结论：Alex 没有 `major_knowledge_search`，无法直接查培养方案/知识点；Ethan 没有任何知识库检索工具，只能 `knowledge_retrieval` 查本地文档 + 网络检索。

---

## 3. 能力矩阵（真实 vs 仅提示词）

| 能力 | Alex | Mia | Ethan | 判定 |
|---|---|---|---|---|
| 概念解释 | ✅ 真实执行（Skill + 模型） | ✅ | ⚠️ 仅提问视角 | 已实现 |
| 数学推导 / 逻辑证明 | ⚠️ 模型生成 + calculator/python_sandbox 校验 | ⚠️ | — | 部分实现 |
| 公式等价/符号校验 | ❌ | ❌ | ❌ | 未实现 |
| 专业知识解释（带来源） | ❌ 无知识库工具 | ✅ `major_knowledge_search` + 8 个专业 Skill | ❌ | 仅 Mia 具备 |
| 课程结构分析 | ❌ | ✅ `course_structure_analysis` | ❌ | 已实现（课程粒度） |
| 先修知识查询 | ❌ | ⚠️ 只能从检索结果 `related_points` 间接得到 | ❌ | 未实现独立能力 |
| 培养学生方案读取 | ❌ | ⚠️ 通过检索，非结构化读取 | ❌ | 部分实现 |
| 学生知识掌握判断 | ❌ | ⚠️ 只有聚合统计，无知识点证据 | ❌ | 未实现 |
| 学习困难识别 | ❌ | ⚠️ 结构信号预测（Skill），无个体证据 | ⚠️ 学习者视角 | 部分实现 |
| 学情分析（学生模式/教师模式） | ❌ | ✅ `learning_analytics_query` + 权限校验 | ❌ | 已实现（统计层） |
| 例题讲解 | ✅ 模型生成 | ✅ | ❌ | 已实现（无独立例题工具） |
| 练习题生成 | ❌ | ❌ | ❌ | 未实现 |
| 代码实践 | ⚠️ `python_sandbox` | ✅ `python_sandbox` + 数据 Skill | ✅ `python_sandbox` | 部分实现（无教学化封装） |
| 学生视角提问 | — | — | ✅ | 已实现 |
| 反例 / 观点质疑 | ✅ `logical_reasoning` | ⚠️ | ✅ `critical_questioning` | 已实现 |
| 跨课程迁移 | ❌ | ✅ `cross_course_knowledge_linking`（依赖已审核关系） | ⚠️ 类比 | 部分实现 |
| 教学质量检查 | ❌ | ❌ | ❌ | 未实现 |
| 最终答案整合 | ❌ | ⚠️ 讨论收束提示 | ❌ | 部分实现（靠模型自觉） |

---

## 4. 每个 Agent 实际收到的上下文（真实代码）

三 Agent 的 `_request_messages()` 完全同构（`agents/discussion.py:412-436`）：

```
system = 独立人格 Prompt
       + 能力画像
       + Skill 候选（按问题关键词筛选）
       + 本人长期记忆（最多 3 条，按 agent_id 检索）
       + 本人经验（最多 3 条，按 agent_id 检索）
       + 协作协议（含工具清单）
user   = 当前问题
       + 最近 8 条公开消息（每条截断 320 字）
       + 当前分工 / 未决分歧 / 收束提示
       + 本人发言次数
       + （可选）课堂 PPT 上下文块
```

**没有**：课程、培养方案版本、章节、知识点、先修关系、学生掌握证据、教学偏好、教学计划。

---

## 5. 三个 Agent 的「真实差异」与「表面差异」

| 维度 | 真实差异 | 说明 |
|---|---|---|
| Prompt / 人格 | ✅ 真实 | 三份独立文件，加载时强制校验 |
| 模型参数 | ✅ 真实 | 温度/输出上限不同 |
| 工具权限 | ✅ 真实 | 见 §2 |
| Skill 集合 | ✅ 真实 | persona + skill_packs 展开，注册表校验 |
| 上下文 | ❌ 无差异 | 同一模板 |
| 调度权重 | ⚠️ 仅首轮 | `pick_opening()` 用关键词打分（`discussion.py:230-241`），之后轮转 |
| 质量责任 | ❌ 无差异 | 没有质量检查角色 |

---

## 6. 能力缺口（按 Agent）

### Alex
- 缺：课程知识检索权限、TeachingPlan 输入、公式/推导校验工具、教学质量自检、练习题生成。
- 风险：所有问题都倾向「长篇理论解释」，没有「按教学深度调整」的机制。

### Mia
- 缺：结构化课程画像读取、知识点级先修查询、学生掌握证据查询、跨课程关系自动发现（只能读已审核关系）。
- 风险：`major_knowledge_search` 依赖 `course_id`/权限 scope；学生若未加入课程，检索会退化为空结果。

### Ethan
- 缺：知识库访问、先修知识感知、理解障碍的结构化记录。
- 风险：容易退化为「泛泛提问」，因为没有课程上下文支撑具体疑问。

---

## 7. 结论

三 Agent 在「人格 / 权限 / Skill」层面是真实差异化的；但在「本轮看到什么、为什么由它发言、发言后谁来把关」这三件事上，系统仍是**同一套模板 + 轮转调度**。第四轮应优先改造这三点，而不是继续堆 Prompt。
