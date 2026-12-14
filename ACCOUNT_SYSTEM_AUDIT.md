# ACCOUNT_SYSTEM_AUDIT.md

> 审计阶段：第一阶段（只读审计）。本文件仅记录事实、风险与建议，未修改任何代码、数据库或文件。
> 审计日期：2026-12-13
> 范围：`multi-agent-classroom` 后端账号/权限实现 + 本地开发库只读查询（仅 SELECT）。

---

## 1. 当前账号体系事实

### 1.1 用户模型

- `User` 定义在 `backend/app/models/organization.py:74-105`，表名 `users`，主键 `id` 为 36 位 UUID 字符串（`:74-82`）。
- **没有 `username` 字段**。登录标识是 `email`（`String(160), nullable=False`，`:86`），并在应用层强制小写规范化（`backend/app/services/identity.py:13-26`）。
- 关键字段：`email`、`full_name`、`role`、`hashed_password`、`school_id`、`major_id`、`student_no`、`status`（active/…）、`must_change_password`（见 `:82-105`）。
- 角色写在 `role: String`（`:93`），**无数据库层枚举约束**；`backend/app/security/roles.py:5-9` 虽定义 `ALL_ROLES`，但写入路径未使用。

### 1.2 密码与会话

- 密码用 scrypt 系哈希：`backend/app/security/passwords.py:9-16,28-39`（`scrypt$16384…` 前缀），校验在 `:42-61`。
- 密码策略 `:64-74`：长度 ≥ 8 且不能为纯数字（演示密码 `123456` 不满足，见 §4）。
- 会话表 `user_sessions` 是唯一权威源（`backend/app/models/auth.py:19-50`），Cookie 只存随机 token（`:25-30`）。
- 有效期：绝对 7 天、空闲 24 小时（`backend/app/core/config.py:100-101,158-163`），每 300 秒滑动续期（`backend/app/security/sessions.py:92-103`）。
- Cookie：`httponly=True`，`samesite=lax`，`secure` 在生产环境强制为 True（`sessions.py:162-171`、`config.py:105-106,149-151`）。
- 退出：`POST /api/auth/logout` 撤销当前 token（`auth.py:140-149`、`sessions.py:110-117`）；改密撤销全部会话（`auth.py:179-202`）。

### 1.3 注册 / 登录 / 首登改密

- 注册 `POST /api/auth/register`（`backend/app/api/routes/auth.py:53-99`）：字段 email/password/name/student_no?/major_id?（`schemas/auth.py:8-13`），**默认 student**（`identity.py:55-67`），**无邮箱验证、无邀请码、无管理员审批**。注册成功即建会话并下发 Cookie（`auth.py:96-99`）。
- 登录 `POST /api/auth/login`（`auth.py:102-137`）：email+password，进程内失败 5 次锁 300 秒（`rate_limit.py:10-43`、`config.py:108-109`）。
- 首登强制改密：`deps.py:15-22,37-43` 白名单之外的路径对 `must_change_password=True` 用户返回 403。

### 1.4 角色与权限

- 守卫集中在 `backend/app/api/deps.py:56-73`：`require_roles` / `require_admin` / `require_teacher` / `require_login`。
- `platform_admin`：`/api/admin/*`（`admin.py:20-101`）、培养方案与知识审核（`admin_curriculum.py:169-787`、`knowledge.py:223-421`）；按 `school_id` 隔离（`admin.py:84-85`），且被明确禁止浏览课程内容（`courses.py:315-316`、`presentations.py:36-37`）——**名为 platform_admin，实为本校管理员**。
- `teacher`：建课/改课/课件/学情/工作空间，服务层统一用 `course.teacher_id == user.id` 校验（`courses.py:54-56`、`teacher.py:33-39`、`learning.py:65-69`、`presentations.py:55-61` 等至少 5 处分散实现）。
- `student`：通过邀请码加入/退出课程（`courses.py:555-598`），只看自己加入的课程（`:213-232`）与个人学情（`learning.py:77-236`）。
- 课堂内另有第三套角色轴：`ClassroomParticipant.role`（`models/classroom.py:89`），由 `Course.teacher_id` 推导（`classroom_service.py:377`）。

### 1.5 测试账号与初始化

- 管理员启动引导 `backend/app/services/bootstrap.py:56-117`（由 `main.py:51-59` 调用）：仅开发环境配置齐全时创建一次，且 `must_change_password=True`.
- `backend/scripts/seed_initial.py:7` **明确不创建用户**，只种学校/学院/专业/课程/先修。
- `DEMO_ACCOUNTS.md:1-13` 描述演示账号：`admin.demo@whut.edu.cn` / `teacher1@whut.edu.cn` / `student1@whut.edu.cn`，统一密码 `123456`，标注"仅本地开发、禁止生产"。
- **仓库中无创建这三个账号的代码**；它们由临时脚本/直接写库生成，不可复现。

### 1.6 开发库只读查询（2026-12-13）

- 共 5 个用户，全部 active：`platform_admin=1` / `teacher=1` / `student=3`。
- 三个演示账号密码可被 `123456` 校验通过；`teacher@test.edu`、`teacher2@test.edu` 两个残留账号实际角色却是 `student`。
- `user_sessions` 27 行，其中 21 行未撤销；`system_bootstrap_state.admin_initialized=True`。

### 1.7 身份与课堂/讨论的关联

- 创建/加入课堂、课程问答：强制登录（`classroom.py:43,78`、`conversations.py:149` + `_validate_course_access`）。
- 自由讨论/通用对话：`get_optional_session`，**匿名可用**（`conversations.py:145-172,339-505`）。
- Agent 检索知识依赖 `Conversation.created_by`（`models/conversation.py:24-25`）。

---

## 2. 开发阶段简化方案

### 2.1 账号命名规则（推荐）

**保留 email 作为唯一登录标识**，不新增 `username` 字段。原因是登录链路（`auth.py`、`identity.py`、`LoginPage.tsx:45-53`）、数据库唯一约束（`organization.py:77`）全部围绕 email；新增 username 会引入第二套唯一性和迁移成本。用语义化邮箱前缀满足"短、直观、易记"：

| 类型 | 登录账号（email） | 内部 ID | 角色 | 备注 |
|---|---|---|---|---|
| 管理员 | `admin.demo@whut.edu.cn` | UUID | platform_admin | 走 bootstrap |
| 教师 | `teacher01@whut.edu.cn`、`teacher02@…` | UUID | teacher | 演示/测试 |
| 学生 | `student01@whut.edu.cn`、`student02@…` | UUID | student | 演示/测试 |
| 测试 | `test01@whut.edu.cn`、`test02@…` | UUID | 按需要 | 自动化用 |

要点：账号名（email）与内部 UUID **分离**；每个账号独立登录；数量可水平扩展；这套命名只是开发种子数据，不约束未来正式部署（正式环境可接学校邮箱/SSO）。

### 2.2 测试账号初始化机制（推荐）

1. 新增**显式、幂等、仅开发环境执行**的 `scripts/seed_demo_users.py`，复用 `identity.create_user` 与 `hash_password`，用 `APP_ENV`（`config.py:22`）做硬门槛；生产环境直接拒绝执行。
2. 管理员仍走 `bootstrap.py`，但演示密码改为**合规强度**（如 `Demo#2026`，≥8 位含非数字），不再用 `123456`。
3. 保留 `must_change_password` 语义（演示环境可统一置 False 以便测试，但脚本里显式写明，不靠手工改库）。
4. 重置演示数据时可重复执行脚本（按 email upsert），并顺带清理 `teacher@test.edu` 等残留账号与过期会话（`sessions.py:131-146`）。
5. 密码**不得写入生产代码或日志**；演示密码只从 `.env` 的开发配置或脚本常量读取，且脚本头部打印"仅开发环境"警示。

### 2.3 角色体系（推荐）

- 保留 `platform_admin / teacher / student` 三角色，但：
  1. 把角色升级为枚举并加数据库 `CheckConstraint`（`organization.py:93`），杜绝脏数据。
  2. 明确"全局角色（能否建课/管平台）/ 课程成员关系（能否看这门课）/ 课堂参与者（能否翻页）"三条轴，互不替代。
  3. 把"教师只能管自己课程"抽成可复用依赖 `require_course_owner`（当前分散在 ≥5 处）。
  4. `platform_admin` 名实不符：要么改名为 `school_admin`，要么放开名副其实的跨平台浏览权限——二选一，避免预期错误。

---

## 3. 权限与安全风险（按优先级）

| 优先级 | 风险 | 证据 |
|---|---|---|
| P0 | 演示密码 `123456` 违反自家策略，且靠手工写库绕过校验 | `DEMO_ACCOUNTS.md:5`、`passwords.py:64-74`、`auth.py:71-73`、DB 只读校验 |
| P0 | 匿名可用 `conversation_id` 修改/删除/发言他人**普通对话**（归属校验只对 `purpose="design"` 生效） | `conversations.py:132-143,339-505` |
| P0 | `agents/tools/experiences/memories/tasks` 模块多个写接口**零鉴权**，可匿名篡改 Agent 记忆/经验、干扰任务 | `agents.py:49-71`、`tools.py:42-184`、`experiences.py:37-104`、`memories.py:36-87`、`tasks.py:56-79` |
| P0 | 课堂发言无状态/参与者校验，结束课堂仍可发消息（见课堂审计 D3/D7） | `conversations.py:390-425` |
| P1 | 登录限流为进程内内存，多实例失效 | `rate_limit.py:10-43`、`config.py:107` |
| P1 | CSRF 校验在无 Origin/Referer 时直接放行 | `csrf.py:19-41` |
| P1 | 邀请码加入课堂不校验课程成员身份，口径宽于课程问答 | `classroom_service.py:338-352` vs `conversations.py:116-128` |
| P2 | 21 个未撤销会话长期累积、无活跃会话上限 | `sessions.py:131-146`、`main.py:24-37` |
| P2 | email 唯一性依赖应用层小写化，绕过 API 写库可产生大小写重复 | `identity.py:16-17`、`organization.py:77` |

---

## 4. 关键文件索引

| 主题 | 路径:行号 |
|---|---|
| 用户模型 | `backend/app/models/organization.py:74-105` |
| 密码策略/哈希 | `backend/app/security/passwords.py:9-74` |
| 注册/登录/退出/改密 | `backend/app/api/routes/auth.py:53-149,179-202` |
| 角色守卫 | `backend/app/api/deps.py:15-73` |
| 会话与 Cookie | `backend/app/security/sessions.py:25-175` |
| 会话/安全配置 | `backend/app/core/config.py:95-163` |
| 管理员初始化 | `backend/app/services/bootstrap.py:22-117` |
| 演示账号文档 | `DEMO_ACCOUNTS.md:1-29` |
| 数据种子（不建用户） | `backend/scripts/seed_initial.py:1-8` |
| 匿名对话接口 | `backend/app/api/routes/conversations.py:145-172,339-505` |
| 无鉴权模块 | `backend/app/api/routes/{agents,tools,experiences,memories,tasks}.py` |
