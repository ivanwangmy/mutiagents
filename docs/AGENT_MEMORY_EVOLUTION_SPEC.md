# AGENT_MEMORY_EVOLUTION_SPEC — 五层记忆与持续进化规范

> 目标：在不破坏现有 Checkpointer/Store 与 `agent_experiences` 的前提下，补齐「学生个体 / 课程知识 / 教学经验 / 评估记录」四层，并建立可追溯、可回滚的成长闭环。

---

## 1. 五层记忆与载体

| 层 | 载体 | 作用域键 | 现有/新增 |
|---|---|---|---|
| 1 会话记忆 | LangGraph Checkpointer | `task:{task_id}` | 现有 |
| 2 学生个体记忆 | 新表 `learner_memories` | `(user_id, course_id)` | 新增 |
| 3 课程知识记忆 | `knowledge_*` 表 + 检索 | `(course_id, knowledge_point_id)` | 现有，补画像 |
| 4 教学经验记忆 | 新表 `teaching_experiences` | `(course_id, knowledge_point_id, problem_pattern)` | 新增 |
| 5 测试评估记录 | 新表 `evaluation_records` | `(case_id, version_set)` | 新增 |

**不得混淆**：会话记忆不写业务结论；学生记忆需证据；课程知识只存已审核事实；教学经验需验证；评估记录只追加不改写。

---

## 2. 学生个体记忆（新增）

```python
class LearnerMemory(Base, TimestampMixin):
    id: str
    school_id: str
    user_id: str
    course_id: str | None
    memory_type: str        # preference / difficulty / goal
    content: str            # ≤200 字
    evidence: list          # [{type, source_id, occurred_at, confidence}]
    confidence: float       # 由证据计算，不高于最高证据
    status: str             # active / invalidated / deleted
    keywords: list
    source_conversation_id: str | None
```

写入条件：

- 学生显式表达偏好（「先给我提示」）→ `preference`，confidence 0.9；
- 教师/系统确认某知识点重复错误（≥2 次）→ `difficulty`，confidence ≤0.9；
- 学生自述目标 → `goal`，confidence 0.5。

禁止：把一次提问写成「困难」；把他人证据写入。

检索：先按 `(user_id, course_id)` 过滤，再按词面 + 置信度 + 时效打分；最多 3 条。

---

## 3. 课程知识记忆

- 继续由 `knowledge_sources/chapters/points/links/chunks` 承担；
- 新增 `CourseProfile` 与知识点级关系后，课程知识记忆 = 画像 + 知识点 + 关系 + 资源；
- Agent 通过工具读取，不把整库塞入 Prompt；
- 未审核内容不得作为「记忆事实」注入。

---

## 4. 教学经验库（新增）

```python
class TeachingExperience(Base, TimestampMixin):
    id: str                       # experience_id
    school_id: str
    course_id: str | None         # 适用课程
    knowledge_point_id: str | None
    problem_pattern: str          # 问题模式（如「混淆需求与需求量」）
    possible_cause: str | None
    recommended_strategy: str     # 8 类策略之一
    recommended_agents: list      # 建议执行者
    validation_method: str        # 如何验证有效
    source_test_case: str | None  # 来源用例 case_id
    verification_count: int       # 独立复现次数
    scope: str                    # course / knowledge_point / general
    version: int                  # 版本号
    review_status: str            # candidate / validated / active / deprecated
    confidence: float
    evidence: list
    created_by: str | None
    reviewed_by: str | None
```

### 4.1 生命周期

```
candidate ──(≥2 独立用例通过 + 人工审核)──> validated
validated ──(版本发布 + 回归无退化)──────> active
active ────(出现反例 / 过期 / 课程改版)──> deprecated
任意状态 ──(违规/错误)──────────────────> rejected（保留审计）
```

硬规则：

- 单用例成功只能停留在 `candidate`；
- 升级 `active` 必须人工审核并记录版本；
- 生产 Agent 只能创建候选，不能自升级、不能改 Prompt/工具权限/模型配置。

### 4.2 检索

```
过滤：review_status=active AND (course_id 匹配 OR scope=general)
排序：0.5×词面相关 + 0.2×confidence + 0.2×验证次数归一 + 0.1×时效
阈值：≥0.45；最多 3 条
```

不适用经验不得注入：课程不匹配、知识点不匹配、已 deprecated 一律排除。

---

## 5. 失败归因（新增）

```python
FAILURE_LABELS = {
    "wrong_strategy", "missing_prerequisite", "incorrect_knowledge",
    "poor_explanation", "missing_artifact", "artifact_invalid",
    "redundant_response", "context_loss", "wrong_depth",
}
```

来源：

| 标签 | 规则来源 |
|---|---|
| wrong_strategy | 计划策略与用例期望策略不一致，且回答未覆盖关键点 |
| missing_prerequisite | 用例期望先修未被提及，且证据显示缺口 |
| incorrect_knowledge | 独立模型/规则判定知识点错误 |
| poor_explanation | 清晰度评分低于阈值 |
| missing_artifact | 期望图表/代码但未产生 |
| artifact_invalid | 代码不可运行/图表引用非法 |
| redundant_response | Agent 间重复 |
| context_loss | 上下文缺失导致答非所问（warnings 含 context_limited） |
| wrong_depth | 深度与偏好/水平不匹配 |

归因结果写入 `evaluation_records.failure_labels`，并可生成经验候选（仍需人工审核）。

---

## 6. 持续成长闭环

```
真实交互 / 测试集执行
   → 规则评价 + 独立模型评价
   → 失败归因
   → 生成 candidate 教学经验（仅候选）
   → 人工审核（validated）
   → 版本发布（active，记录版本）
   → 固定回归集验证
   → 无退化则保留；退化则回滚版本
```

版本记录（每条评估/经验都带）：

| 版本 | 来源 |
|---|---|
| `prompt_version` | prompts 文件 sha256 |
| `model_config_version` | model+temperature+max_tokens 的 sha256 |
| `planner_version` | `PLANNER_VERSION` 常量 |
| `tool_version` | 工具注册表快照 sha256 |
| `experience_version` | 经验表最大 version |
| `testset_version` | 测试集文件 sha256 |

---

## 7. 权限与安全

| 操作 | 允许角色 |
|---|---|
| 读学生个体记忆 | 学生本人 / 授课教师（限本人课程）/ 管理员 |
| 写学生记忆 | 系统（有证据）/ 学生本人（偏好/目标） |
| 创建教学经验候选 | Agent 系统 / 教师 / 管理员 |
| 审核/发布经验 | 管理员（必须人工） |
| 修改 Prompt/工具权限/模型配置 | 任何 Agent 一律禁止 |

注入时声明：经验是「只读参考」，不得改变核心 System Prompt、工具权限与安全规则。

---

## 8. 异常

| 情况 | 行为 |
|---|---|
| Store 不可用 | 退化为无长期记忆，不影响任务 |
| 经验检索异常 | 返回空，不阻断 |
| 证据缺失 | 记忆 confidence 降低，不写 active |
| 版本冲突 | 拒绝升级，保留旧版本 |
| 经验过期 | 置 `deprecated`，不再检索 |

---

## 9. 测试

1. 学生 A 的记忆不会注入学生 B。
2. 课程 A 的经验不会用于课程 B。
3. 单例成功经验保持 `candidate`，不能直接 `active`。
4. `deprecated` 经验不再被检索。
5. Agent 尝试修改配置被拒绝（现有 `RISK_PATTERNS` 扩展）。
6. 失败归因 9 类均可落库。
7. 版本字段齐全，可回滚。

---

## 10. 与现有代码对应

| 现有 | 改造 |
|---|---|
| `memory/manager.py` | 保留 Agent 私有记忆；新增 `learner_memories` 服务，不复用其 namespace |
| `memory/experience.py` | 保留 Agent 行为经验；新增 `teaching_experience_service` |
| `models/memory.py` | 不改现有表；新增 `models/teaching.py` 中的表 |
| `agents/discussion.py` | 注入学生记忆与教学经验时按 user/course 过滤 |
| `api/routes/experiences.py` | 新增教学经验审核接口（独立路由） |
