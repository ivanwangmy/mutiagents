# PPT 实时协同与平台图标替换验收报告

- 验收日期：2026-12-02
- 验收环境：Windows / Python 3.14 / Node + Vite 8 / PostgreSQL 16（Docker `ai-classroom-postgres`）/ DeepSeek 在线模型
- 验收账号：`teacher1@whut.edu.cn`、`student1@whut.edu.cn`（密码 `123456`）；临时学生 `e2e.student2@whut.edu.cn` 仅用于双学生隔离验证，验收后已删除
- 验收课程/课件：`商务数据分析 / 经济2403`（课程 `a526625a-…`），课件 `第3章 数据探索`（`eff81547-…`，63 页）
- 相关文件：
  - 审计方案：[PPT_SYNC_AUDIT.md](computer:///d:/eduagents/multi-agent-classroom/docs/PPT_SYNC_AUDIT.md)
  - 本报告：[PPT_SYNC_ACCEPTANCE_REPORT.md](computer:///d:/eduagents/multi-agent-classroom/docs/PPT_SYNC_ACCEPTANCE_REPORT.md)

## 总体结论

第三步（翻页模式）与第四步（Agent 课件上下文）已完成实现并通过接口级端到端验收：**26/26 项检查全部通过**，后端相关测试 **37 passed**，前端 `tsc -b && vite build` 通过。自由翻页模式下两名学生分别基于自己的第 5 / 8 页获得上下文，教师共享页翻到第 2 页不覆盖学生个人页；切回同步后学生改个人页被 409 拒绝且新一轮提问回到共享第 2 页；多 Agent 任务共用同一份页码快照。图标替换与两条前端交互路径已实机验证。

---

## 12 项交付内容

### 1. 平台图标替换

| 项目 | 结果 |
| --- | --- |
| 图形来源 | 用户提供的 `智慧教育协作星环标志.png`，仅做白边裁切与多尺寸导出，未重绘、未改动结构/配色/比例 |
| 生成资源 | `public/brand/edu-mais-mark-{1024,512,256,128,64,32}.png`、`public/favicon.ico`（16/32/48）、`public/apple-touch-icon.png`（180） |
| 接入位置 | `index.html` 的 `icon` / `apple-touch-icon`；`BrandMark.tsx` 全站标识；侧边栏、登录页、空状态等复用同一组件 |
| 旧资源 | `public/favicon.svg` 已删除，避免浏览器继续使用旧图标 |
| 验证 | 资源请求均 200；登录页与侧边栏实际显示新标志；`npm run build` 后新资源进入 `dist` | 

### 2. 两种 PPT 翻页模式

| 能力 | 实现 | 验证 |
| --- | --- | --- |
| 创建时选择 | 创建课堂第 1 步新增“PPT 翻页方式”：实时同步（默认）/ 自由翻页；第 4 步摘要回显 | 浏览器实测：可选中“自由翻页”，创建后标题栏显示“学生可自由翻页” |
| 课堂内切换 | 教师右栏“PPT 翻页方式”单选卡片；切回同步前二次确认 | 接口 `PATCH /navigation-mode` 实测 200，事件 `navigation_mode_changed` 落库；**UI 切换按钮未单独实机点击（未验证）** |
| 学生自由翻页 | 自由模式下学生可上一页/下一页/缩略图跳页/键盘左右键，写入个人阅读页 | 浏览器实测：第 1 → 2 页成功，页码显示“2 / 63 · 自由”，右栏“我的阅读页 第 2 / 63 页” |
| 同步模式约束 | 学生翻页按钮禁用，个人页接口返回 409 | 接口实测 409；**按钮禁用的浏览器实测（未验证）**，逻辑由 `canPage` 控制并已代码核对 |
| 教师端 | 教师翻页始终写共享页，自由模式下不改变学生个人页 | 接口实测：共享页 2、学生个人页保持 5 |

### 3. 数据库与接口

- 迁移：`alembic/versions/c9d0e1f2a3b4_add_classroom_navigation_mode.py`（down_revision `b3c4d5e6f7a8`），已在开发库执行 `alembic upgrade head`。
- 新增字段：
  - `classroom_sessions.navigation_mode varchar(16) not null default 'synchronized'`
  - `classroom_participants.current_slide_index integer null`
  - `task_executions.context_user_id varchar(36) null` + FK `fk_task_executions_context_user`（`ON DELETE SET NULL`）
- 新增接口：
  - `POST /api/classroom-sessions/{id}/reading-page`：学生保存个人阅读页；同步模式 409、非参与者 403、教师 403、越界 400、非法值 422。
  - `PATCH /api/classroom-sessions/{id}/navigation-mode`：仅教师；学生 403。
- 响应扩展：`ClassroomSessionOut.navigation_mode`、`my_slide_index`；创建接口接受 `navigation_mode`。
- 实测结果：创建自由模式课堂返回 `independent`；学生 A 个人页 5、学生 B 个人页 8 均持久化；教师共享页 2 独立保存。

### 4. SSE 事件

| 事件 | 触发 | 实测 payload |
| --- | --- | --- |
| `slide_change` | 教师翻共享页 | `{slide_index:2, changed_by:<teacher>, navigation_mode:"independent"}` |
| `reading_page_changed` | 学生改个人页 | `{user_id, slide_index}`，本轮落库 2 条（5、8） |
| `navigation_mode_changed` | 教师切换模式 | `{navigation_mode:"synchronized", current_slide_index:2, changed_by}` |
| `participant_joined` | 学生加入 | 2 条 |
| `task_started` | 任务启动 | 新增 `classroom_context:{current_slide_index, context_scope, navigation_mode, page_context_version}` |

- 事件均写入 `classroom_events` / `task_events`，接口级逐条核对通过。
- 前端 Store 已注册新事件：`reading_page_changed` 仅本人应用，`navigation_mode_changed` 拉取详情，`slide_change` 仅在教师或同步模式更新页面；**双浏览器端到端实时跟随的 UI 实测（未验证）**，事件与 handler 已分别验证。

### 5. AgentContext 装配

- `build_classroom_context(db, session_id, question, viewer_user_id)`：
  - `synchronized` → 教师共享页，`context_scope="classroom"`；
  - `independent` + 学生提问 → 该生 `current_slide_index`，`context_scope="student"`；
  - 学生无个人页时回落到共享页，且不伪造 `student` scope；
  - 教师提问始终使用共享页。
- 快照字段：`current_slide`（标题/正文 ≤1200 字/结构化内容 ≤600 字/备注 ≤300 字/解析限制）、跨页检索、`available_pages`、`snapshot_at`、`navigation_mode`、`context_scope`、`viewer_user_id`、`presentation_title/version`、`total_slides`、`page_context_version`。
- 同一任务只快照一次，写入 `task_executions.classroom_context`；任务恢复时复用原快照，中途翻页不改变本轮上下文。
- 实测：学生 A 快照 `p5/student`、学生 B `p8/student`、教师 `p2/classroom`、切同步后学生 `p2/classroom/synchronized`；`page_context_version` 随页码变化（`8f777754f2eb`、`342a4bb3e22f`、`79e6fa5e7ae5`）。

### 6. 当前页内容注入

- 提示词块包含：来源（学生个人阅读页/课堂共享页 + 模式）、课件名与版本/总页数、当前页标题、当前页正文、结构化内容、备注、解析限制、相关课件页、引用白名单。
- “使用规则”明确要求：不得假设用户提到的知识点就在当前页；区分课件原文/知识补充/推理；跨页必须注明来源；不得把旧页当作当前页。
- 实测：学生 A 的提示上下文包含第 5 页 `数据质量分析——缺失值的影响` 正文与结构化内容（`parse_limited=true`）；学生 B 为第 8 页 `异常值分析——简单统计分析`；教师/同步任务为第 2 页 `目录`。
- 引用门控：Agent 只能引用 `available_pages`。实测中发现同一对话历史里的旧页（p5）会诱导 Agent 误引，白名单成功拦截并促使其更正为当前页 p2（详见“风险与限制”）。

### 7. 多 Agent 一致性

- 多 Agent 路径把同一份 `classroom_context_block` 与 `available_pages` 传入 `DiscussionRunner`，不会为每个 Agent 重新取页。
- 实测：课堂组合改为 `alex + mia` 后在同步模式提问，任务 `participating_agent_ids=["alex","mia"]`，快照唯一 `p2/classroom`，两位 Agent 的发言均以 `[p2]` 为当前页并达成一致。

### 8. 权限与隔离

| 场景 | 期望 | 实测 |
| --- | --- | --- |
| 学生修改课堂共享页 | 403 | 403 |
| 学生切换翻页方式 | 403 | 403 |
| 非课堂成员修改个人页 | 403 | 403 |
| 同步模式下学生改个人页 | 409 | 409 |
| 个人页码 0 / 999 | 422 / 400 | 422 / 400 |
| 教师翻页影响学生个人页 | 不覆盖 | 共享 2、个人 5 |
| 自由模式两学生互不污染 | 各自页 | 5 / 8 |

### 9. 端到端验收结果

脚本场景：教师创建自由翻页课堂（单 Agent 控时）→ 学生 A/B 加入 → 各翻到 5/8 页 → 教师翻 2 页 → 分别提问 → 切回同步 → 再提问 → 改双 Agent 复测。结果 **26/26 PASS**：

- 快照：A=p5/student、B=p8/student、教师=p2/classroom、同步后=p2/classroom/synchronized；
- `task_started` 事件与落库快照一致；
- 课堂事件类型/顺序/字段正确；
- 多 Agent 共用一个快照；
- 全部权限断言通过；
- 相关后端测试 `test_classroom.py`、`test_classroom_context.py`、`test_classroom_task_wiring.py`、`test_classroom_prompt_injection.py`、`test_discussion.py`：**37 passed**；
- 前端构建：`tsc -b && vite build` 通过（17.07s）。

### 10. 截图与实机证据

- 教师创建课堂（自由翻页生效）：[teacher-session](computer:///C:/Users/王明宇/AppData/Local/Temp/trae/screenshots/page-2026-12-02T04-47-45-581Z.jpg)
- 学生自由翻页第 2 页：[student-page2](computer:///C:/Users/王明宇/AppData/Local/Temp/trae/screenshots/page-2026-12-02T04-49-29-197Z.jpg)
- 本轮参考 + Agent 回复：[class-chat-reply](computer:///C:/Users/王明宇/AppData/Local/Temp/trae/screenshots/class_chat_reply.jpg)

浏览器实测结论：
- 创建弹窗出现“PPT 翻页方式”并可选择“自由翻页”；
- 课堂页顶栏显示“学生可自由翻页”，右栏“翻页方式 自由翻页”“我的阅读页 第 1/63 页”；
- 学生点击下一页后为“2 / 63 · 自由”，课件图切换为第 2 页目录；
- 学生提问后聊天面板顶部出现“本轮参考：第 2 页”，Agent 回答以 `[p2]` 为当前页。

### 11. 文件清单

后端：

- `app/models/classroom.py`、`app/models/task.py`
- `alembic/versions/c9d0e1f2a3b4_add_classroom_navigation_mode.py`
- `app/schemas/classroom.py`
- `app/services/classroom_service.py`
- `app/api/routes/classroom.py`
- `app/services/classroom_context.py`
- `app/services/task_service.py`
- `app/api/routes/conversations.py`
- `tests/test_classroom.py`、`tests/test_classroom_context.py`

前端：

- `index.html`
- `public/brand/edu-mais-mark-*.png`、`public/favicon.ico`、`public/apple-touch-icon.png`（删除 `public/favicon.svg`）
- `src/components/brand/BrandMark.tsx`
- `src/types/classroom.ts`
- `src/services/api.ts`
- `src/store/classroomSession.ts`
- `src/store/classroom.ts`
- `src/pages/ClassroomSessionPage.tsx`
- `src/components/classroom/CreateClassroomDialog.tsx`

文档：

- `docs/PPT_SYNC_AUDIT.md`、`docs/PPT_SYNC_ACCEPTANCE_REPORT.md`

### 12. 未完成项、未验证项与风险

**未验证（需后续补测）**

1. 同步模式下学生端翻页按钮/缩略图的浏览器实机禁用状态（接口 409 与代码 gating 已验证）。
2. 教师通过右栏按钮切换模式的浏览器实机操作与二次确认弹窗（接口与事件已验证）。
3. 双浏览器同时在线时，教师翻页/学生改页的 SSE 实时 UI 跟随（事件落库与前端 handler 已验证）。
4. 移动端/窄屏下新增模式控件的响应式表现。

**已知限制与风险**

1. 课堂对话仍是全课堂共享会话：自由翻页模式下每轮上下文按提问者隔离，但消息历史对全班可见，不构成内容级隐私隔离。
2. 同一对话中的历史发言可能诱导 Agent 引用旧页；本轮实测出现过一次误引 p5 被白名单拦截并更正。引用门控已生效，但提示词对“旧页不得当当前页”的约束仍需在长对话中持续观察。
3. 课堂/任务事件使用进程内 `memory` 广播后端，多进程/多副本部署时 SSE 需要外部广播（如 Redis）支持，本任务未改动。
4. 自由模式学生个人页只保留“页码”，不保存每页的独立浏览进度或笔记。

---

## 附录：关键接口与事件速查

- `POST /api/courses/{course_id}/classroom-sessions` `{presentation_id, title?, agent_ids?, navigation_mode?}`
- `POST /api/classroom-sessions/join` `{invite_code}` 或 `{session_id}`
- `POST /api/classroom-sessions/{id}/slide` `{slide_index}`（教师）
- `POST /api/classroom-sessions/{id}/reading-page` `{slide_index}`（学生，自由模式）
- `PATCH /api/classroom-sessions/{id}/navigation-mode` `{mode}`（教师）
- 事件：`slide_change` / `reading_page_changed` / `navigation_mode_changed` / `participant_joined` / `participant_left` / `session_ended` / `agent_combo_changed`
- 任务快照：`task_executions.classroom_context`；事件摘要：`task_started.payload.classroom_context`
