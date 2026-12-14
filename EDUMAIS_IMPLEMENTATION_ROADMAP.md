# EDUMAIS_IMPLEMENTATION_ROADMAP.md

> 审计阶段：第一阶段交付。**未开始实施**。本路线图基于四份审计报告，按依赖关系排序。
> 原则：先审计后实施、不推翻现有架构、复用现有 API/模型/服务、不新增第四个 Agent、不破坏自由讨论与 PPT 同步、不用 Mock 伪造数据。

---

## 阶段总览

| 阶段 | 主题 | 依赖 | 优先级 | 状态 |
|---|---|---|---|---|
| 一 | 账号体系简化 | 无 | P0/P1 | ✅ 已完成 |
| 二 | 项目文档清理 | 阶段一完成（DEMO_ACCOUNTS 修订） | P2 | ✅ 已完成 |
| 三 | 课堂生命周期完善 | 阶段一（鉴权） | P0/P1 | ✅ 已完成 |
| 四 | 课堂稳定性优化 | 阶段三 | P1/P2 | ✅ 已完成 |
| 五 | 完整回归测试 | 全部 | — | ✅ 已完成 |

> 实施状态（2026-12-13）：五个阶段均已实施。详见文末「实施结果记录」。
> 已知既有失败 6 项（discussion 1 + orchestration 5）在干净 HEAD 上复现，非本次改动引入。

---

## 阶段一：账号体系简化

**目标**：开发账号短、易记、可复现，且安全边界不降低。

### 后端修改
- 新增 `backend/scripts/seed_demo_users.py`：幂等创建 admin.demo / teacher01 / student01 / test01…（email 作为登录名），复用 `identity.create_user` + `hash_password`，`APP_ENV != development` 直接退出（`bootstrap.py`、`config.py:22`）。
- 修订 `backend/app/services/bootstrap.py`：bootstrap 密码改为合规强度，保留 `must_change_password` 语义。
- 修订 `DEMO_ACCOUNTS.md`：新账号清单 + 新密码 + "禁止生产"警示。
- 补全鉴权：给 `agents.py`、`tools.py`、`experiences.py`、`memories.py`、`tasks.py` 加 `require_login`（P0-2）。
- 对话写权限：给课堂会话的 `send_message` 加归属/角色/状态校验（与阶段三 P0-1 合并实施）。

### 数据库变更
- 可选：`User.role` 加 `CheckConstraint`（现有脏数据需先修）。
- 可选：清理残留测试账号与过期会话（运维脚本，非迁移）。

### 前端修改
- 无（登录页不变）；`DEMO_ACCOUNTS.md` 加 README 链接。

### 验收
1. `seed_demo_users.py` 重复执行幂等、生产环境拒绝执行。
2. 所有演示账号密码通过 `password_problem` 校验。
3. 匿名访问 Agent 记忆/经验/任务接口返回 401。
4. 三个演示账号可独立登录，角色正确，互不影响。

---

## 阶段二：项目文档清理

**目标**：只保留持续有价值的正式文档，清理前不批量删除。

### 前置条件
阶段一完成（因 `DEMO_ACCOUNTS.md` 需先修订）；`PROJECT_MD_CLEANUP_AUDIT.md` 清单经人工确认。

### 操作范围
- **先归档**：`docs/archive/` 下建 `raw-outputs/`、`historical-reports/`，移入四份大体积 `*_ALL_OUTPUTS.md` 和历史验收报告（**需同步修改 5 个分析脚本的输出/校验路径**）。
- **再删除**（确认后）：`backend/data/r6_eval/s5_smoke_report.md`、两份内容损坏的报告（`AGENT_ROUND3_OUTPUT_QUALITY.md`、`AGENT_TEMP_KNOWLEDGE_TEST.md`），并修正引用方。
- **修订**：`README.md` 文档清单（当前声称"历史报告已清理"与实际不符）；`PPT_SYNC_ACCEPTANCE_REPORT.md` 的 `computer:///` 本地路径；`TOOL_CALLING.md` 的断链。
- **保留**：运行时 prompts、运行时 knowledge、核心设计/规范、audit 五件套、test-case-prompts。

### 验收
1. `registry.load()` 正常（4 个 prompt MD 在位）。
2. `verify_quality_sprint_artifacts.py` 等脚本路径修正后仍通过。
3. 无断链（检查 `AGENT_IMPROVEMENT_REPORT.md`、`PERSONALITY_TEST_REPORT.md`）。
4. 总 MD 数量与体积显著下降，核心文档齐全。

---

## 阶段三：课堂生命周期完善

**目标**：区分退出/结束/归档/删除，补齐状态校验。

### 后端修改（顺序）
1. **P0-1 发言守卫**：`assert_can_post(conversation, user)`（课堂会话强制登录、活跃参与者、`status=="active"`）。
2. **P1-1 重入修复**：`join_session` 复用已退出参与者行，重置 `left_at`（`classroom_service.py:327-396`）。
3. **P1-2 结束幂等 + 禁改 + 停任务**：`end_session` 幂等；所有变更端点 `assert_session_active`；调用 `stop_task`。
4. **P1-2 课件删除保护**：`presentation_service.py:242` 的 `"live"` 改为 `"active"`。
5. **P1-3 归档/删除**：`ClassroomSession.status` 支持 `archived`；新增 `deleted_at`；新增 `archive_session`/`delete_session`（软删）服务与路由，教师专属、二次确认在前端。
   - 只教师可操作自己的 ended/archived 课堂；
   - 软删不清 `messages`/`learning_events`/PPT；
   - 归档不进默认列表但可回看。
6. **P1-5 SSE 回放**：订阅权限放宽到有回看资格者，仅回放只读事件。

### 数据库变更
- 新增迁移：`classroom_sessions.deleted_at`（可空），`status` 允许 `archived`。
- 不删除任何历史数据表/列。

### 前端修改
- `services/api.ts`：新增 `archiveSession`/`deleteSession`/`listSessions(include_archived)`。
- `ClassroomHubPage.tsx`：归档 Tab、筛选、操作入口。
- `ClassroomSessionPage.tsx`：离开/结束/归档/删除确认弹窗；ended 只读保持。
- `store/classroomSession.ts`：ended SSE 回放支持。

### 验收
1. 匿名/非参与者/ended 课堂发言分别 401/403/409。
2. 退出→重入 200 且无重复参与者行。
3. 重复 end 幂等；ended 课堂翻页/加入返回 409；运行任务被停止。
4. active 课堂在用课件删除返回 409。
5. 学生不能归档/删除；软删后消息与学情证据仍在。
6. ended 课堂可用 `Last-Event-ID` 回放事件。

---

## 阶段四：课堂稳定性优化

### 后端
- 历史消息分页（`conversation_service.py:126-135`）。
- 切回同步模式重置学生个人页（`classroom_service.py:469-491`）。
- SSE 多进程方案评估（Redis bus，P3，可暂缓）。

### 前端
- SSE 重连携带最新 `lastEventId`（`store/classroomSession.ts:117,133-134`、`store/classroom.ts:542`）。
- 删除死代码文案 `ClassroomLayout.tsx:62-66`。
- 课堂中心搜索/筛选（`ClassroomHubPage.tsx`）。

### 验收
1. 断线重连后事件不丢。
2. >200 条历史消息可分页加载。
3. 同步/自由模式切换后页码正确归位。

---

## 阶段五：完整回归测试

### 测试范围
- 账号：三个演示账号登录隔离、角色权限矩阵、匿名接口拦截。
- 教师端：创建→翻页→讨论→结束→归档→删除全流程。
- 学生端：邀请码加入→自由翻页→退出→重入→回看。
- Agent：三 Agent 真实运行、工具调用、无伪造状态。
- PPT：上传/解析/当前页/同步与自由模式/结束后可查看。

### 执行命令（建议）
```bash
cd multi-agent-classroom/backend
.venv/Scripts/python.exe -m pytest -q
cd ../frontend
npm run build
```

### 验收标准
- 后端测试全绿；前端构建通过。
- 课堂生命周期各状态迁移符合阶段三验收。
- 不出现 P0/P1 未修复项。

---

## 依赖关系说明

- 阶段一的鉴权修复是阶段三 P0-1 的前置（发言守卫依赖统一会话校验）。
- 阶段二的脚本路径修订依赖阶段三/四不再改动这些脚本的输出目的地；建议阶段三完成后再移动原始输出文件。
- 阶段四的 SSE 续传依赖阶段三 P1-5 的订阅权限放宽。
- 阶段五必须在前四阶段完成后执行。

**当前状态：五个阶段均已实施完成（2026-12-13）。**

---

## 实施结果记录（2026-12-13）

### 阶段三：课堂生命周期完善
- **P0-1 发言守卫**：`classroom_service.assert_can_post` 统一校验——课堂会话强制登录、活跃参与者、`status=="active"`；自由讨论匿名行为保留。`send_message` 与 `send_message_stream` 均接入。
- **P1-1 重入**：`join_session` 复用同 `(session,user)` 参与者行并重置 `left_at`，发 `participant_rejoined`，消除唯一约束 500。
- **P1-2 结束**：`end_session` 幂等（不覆盖 `ended_at`、不重复 emit），终止该对话下 pending/running 任务；翻页/个人页/模式/Agent/加入统一 `assert_session_active` 守卫。
- **P1-3 归档/软删**：新增 `status="archived"` 与 `deleted_at`（迁移 `a7b8c9d0e1f2`），`archive_session`/`delete_session` 教师专属；软删不级联消息/学情/PPT；默认列表隐藏归档与软删，`include_archived` 可回看。
- **P1-4 课件保护**：`presentation_service.delete_presentation` 状态检查由错误的 `"live"` 修正为 `"active"`。
- **P1-5 SSE 回放**：订阅权限放宽为活跃参与者或（ended/archived 下）教师/课程成员；前端不再对非 active 自动断连。

### 阶段四：稳定性
- 历史消息 `before` 游标分页（默认行为不变）；切回同步模式清空学生个人页；`Last-Event-ID` 由 EventSource 原生续传，后端已读取该请求头。
- 前端：课堂中心搜索/筛选、归档状态标签、归档/删除入口与二次确认；离开确认。

### 阶段五：回归验证
- 新增生命周期测试 6 项（`test_classroom.py`）：发言守卫、重入、结束幂等+禁改、归档软删、课件保护；`test_presentations.py` 用例状态修正为 `active`。
- 全量测试：**907 通过 / 1 跳过 / 7 失败**（249s）。失败项均在干净 HEAD 上复现，非本次改动引入：orchestration 5、discussion 1、citation 外部网络 1。
  - `test_citation_verification_live_verifies_real_doi` 在全量批次中因 CrossRef `ConnectTimeout` 失败；单独重跑通过，属外部网络抖动，与课堂改动无关。
  - `test_upload_docx_parses_and_stays_pending_review`（docx 字节元数据 diff）与 presentations `"live"` 状态用例为既有/已修正项，最终全量批次未再失败。
- 前端 `npm run build` 通过；迁移 `alembic upgrade head` 至 `a7b8c9d0e1f2`；后端/前端服务健康检查 200。
