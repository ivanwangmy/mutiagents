# MULTI_AGENT_ORCHESTRATION_SPEC — 三 Agent 协作机制规范

> 目标：在现有 LangGraph 父图（`dispatch → agent_turn`）上，接入 TeachingPlan，实现真正的动态选择、条件参与、差异化上下文、观点质疑、最终整合与质量检查。
> 硬约束：不新增 Agent；不强制每轮三人发言；不伪造思考/工具状态。

---

## 1. 现状（审计结论）

- `dispatch` 固定 `pick_opening()` 选首位，之后 `next_agent()` 按发言次数轮转（`agents/discussion.py:230-312,596-609`）。
- `_request_messages()` 对三 Agent 同构（`discussion.py:412-436`）。
- Agent 是否发言只由模型自己的 `WAIT/FINISH` 决定，调度器无教学判断。
- 无最终答案整合节点、无质量检查节点。

---

## 2. 目标 LangGraph

```
START → prepare_plan → dispatch ─┬→ agent_turn → dispatch
                                 ├→ finalize → END
                                 └→ END（预算/超时）
```

| 节点 | 职责 |
|---|---|
| `prepare_plan` | 读取 `task_executions.teaching_plan`；缺失时调用 Planner 生成（幂等） |
| `dispatch` | 按 `plan.agents` 顺序 + 完成状态 + 预算选择下一位；无候选则去 `finalize` |
| `agent_turn` | 注入计划与 Agent 专属上下文，执行模型/工具，发布消息 |
| `finalize` | 质量检查；必要时生成整合答案；写 `quality_checks` 结果 |

> `prepare_plan` 可以在 `task_service` 中完成，图内只读取；实现时二选一，避免重复调用。

---

## 3. 调度规则（替代轮转）

### 3.1 候选来源

```
candidates = plan.agents（按优先级排序，且必须属于会话参与者）
```

- 非候选 Agent 永不调度；即使模型想发言也不进入。
- `plan.agents` 为空（Planner 失败）→ 回退旧逻辑 `pick_opening + next_agent`，标记 `planner_fallback`。

### 3.2 选择规则

1. 尚未发言、且未 `FINISH` 的候选，按计划顺序优先；
2. 若当前 Agent 通过 `receiver` / `next_speaker` 指定了候选内的 Agent，优先尊重；
3. 若候选都已发言：允许一次「定向回应轮」——仅当存在未决分歧且分歧双方都在候选内；
4. 否则进入 `finalize`。

### 3.3 参与人数与停止

| 条件 | 行为 |
|---|---|
| 计划 1 人 | 该 Agent 发言后直接 `finalize` |
| 计划 2 人 | 两人都发言或都 WAIT/FINISH 后 `finalize` |
| 计划 3 人 | 最多 3 轮发言；无新增价值即停 |
| 连续 WAIT 达到候选人数 | `stop_reason=no_participant_willing` |
| 预算不足 | 沿用 `_wrap_up_turn` |

---

## 4. 上下文注入

### 4.1 公共块（所有 Agent）

```
## 教学计划
问题类型 / 教学目标 / 深度 / 主策略 / 参与分工 / 质量要求
## 用户当前问题
## 公开讨论记录（最近 8 条）
## 当前分工与未决分歧
```

### 4.2 Agent 专属块（`teaching_context.render_for_agent`）

| Agent | 专属块 |
|---|---|
| Alex | 知识点定义与来源、先修链、成立条件、PPT 当前页 |
| Mia | 课程画像、知识点关系、学情证据摘要、偏好、已验证经验 |
| Ethan | 常见误区、学生可能卡点、反例素材、当前知识点 |

### 4.3 禁止

- 不把完整 `TeachingContext` 原样塞入；
- 不把其他 Agent 的私有记忆/经验注入；
- 不注入未审核关系与未审核知识点；
- 不把学情数字当作掌握结论。

---

## 5. 观点质疑与防重复

| 机制 | 现有 | 调整 |
|---|---|---|
| CHALLENGE 必须带 receiver | ✅ | 保留 |
| reply_to 销账未决分歧 | ✅ | 保留 |
| 分工提示 | ✅ `_turn_brief` | 增加计划中的 `focus` |
| 防重复 | Prompt 约束 | `finalize` 增加相似度检测（>0.85 标记 `redundant_response`） |
| 定向信息传递 | ✅ MessageBus | 保留 |

---

## 6. 最终答案整合

### 6.1 触发

- 参与者 ≥2 且实际发言 Agent ≥2；
- 且 `plan.synthesis.required=true`；
- 且任务未因预算/超时中止。

### 6.2 整合者

| 场景 | 整合者 |
|---|---|
| 概念/推导/计算 | Alex |
| 学习路径/学情/数据分析 | Mia |
| 辩论/案例 | 计划指定（默认 Alex 收束，Mia 补充结构） |

### 6.3 整合 Prompt 约束

- 输入：本轮全部 Agent 发言（含 receiver/reply_to）、工具结果摘要、`plan`；
- 输出：`message_type=conclusion`，结构为「结论 / 依据 / 仍存分歧 / 下一步」；
- 禁止新增未出现的事实；引用知识必须来自本轮工具或上下文来源；
- 失败时保留原发言，发 `synthesis_failed` 事件，不生成伪结论。

---

## 7. 质量检查

`finalize` 内执行 `plan.quality_checks`：

| 检查 | 实现 | 失败处理 |
|---|---|---|
| knowledge_citation | 正则/来源比对 | 追加 `quality_issues`，不删回答 |
| prerequisite_mentioned | 关键词 + 上下文先修名 | 同上 |
| no_duplicate | 文本相似度 | 标记 `redundant_response` |
| artifact_required | 检测代码块/图表引用 | 标记 `missing_artifact` |
| no_hallucination | 页码/来源白名单 | 标记 `artifact_invalid` |

结果写入 `task_executions.quality_report`（JSON，新增列）与内部事件 `quality_check_completed`。

---

## 8. 事件协议

| 事件 | 可见性 | payload |
|---|---|---|
| `teaching_plan_ready` | 内部（HIDDEN_EVENT_TYPES） | problem_type, agents, depth |
| `agent_skipped` | 内部 | agent_id, reason（不在计划内） |
| `quality_check_completed` | 内部 | checks, issues |
| `synthesis_completed` | 公开 | message_id, agent_id |
| 现有事件 | 不变 | — |

> 前端不得用定时器伪造任何状态；`agent_skipped` 只用于审计，不下发。

---

## 9. 权限与安全

- 调度只能使用会话参与者；`participant_violation` 逻辑保留（`discussion.py:616-621`）。
- 计划中的 Agent 必须是 `registry.validate_participants` 的结果。
- 整合者必须是参与者。
- 工具调用继续走 `ToolContext` 权限与次数限制。

---

## 10. 异常与回退

| 异常 | 行为 |
|---|---|
| 计划缺失 | 图内生成或回退旧调度 |
| 计划引用了非参与者 | 丢弃该候选并记录 `plan_invalid_agent` |
| 整合失败 | 不发布 conclusion，发内部事件 |
| 质量检查异常 | 记录但不阻断 |
| 预算不足 | `_wrap_up_turn`，整合跳过 |

---

## 11. 测试

1. 计划只含 Alex 时，Mia/Ethan 不产生消息。
2. 计划含 Alex+Mia 时，Ethan 不产生消息。
3. 计划含三人时，允许 CHALLENGE 与 reply_to 销账。
4. 非参与者被计划引用 → 丢弃并记录。
5. 整合答案包含「共识/分歧」，且不含新事实（对照发言文本）。
6. 质量检查能识别重复与缺失引用。
7. Planner 回退时旧调度仍可运行。
8. SSE 中不出现内部计划/质量事件。

---

## 12. 与现有代码对应

| 文件 | 改动 |
|---|---|
| `agents/discussion.py` | 新增 `plan` 参数、`prepare_plan`/`finalize` 节点、候选调度、差异化上下文、整合调用 |
| `services/task_service.py` | 持久化上下文与计划；传给 Runner |
| `events/broker.py` | 注册新的内部事件类型 |
| `models/task.py` | `teaching_plan`、`quality_report` 列 |
| `agents/personas/*.yaml` | 新工具授权、能力画像微调 |
| `agents/prompts/*.md` | 增加「按计划调整讲解方式」「整合与自检」段落 |
