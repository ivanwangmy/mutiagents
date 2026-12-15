# 学生端个人学情分析报告（第四轮）

日期：2026-12-15。性质：第四轮交付报告。

## 1. 完成内容

基于第二/三轮的统一数据底座与真实学习证据，完成学生端两个层级的学情分析，**禁止 mock 数据**。

前端新增/升级：
- 新页面 `StudentLearningPage`（路由 `/learning`）：个人跨课程整体学情。
  - 已加入课程数、累计有效证据数；
  - 每门课程卡片（证据数 / 数据不足状态），点击进入单课程学情；
  - 最近分析结论列表 + 证据钻取抽屉（EvidenceDrawer：证据 ID、覆盖率、涉及学生、主要错误、生成时间、分析/提示词/模型版本）；
  - 空状态：任务书原文文案「正在积累学习数据…」；
  - 「和 Mia 讨论学情」入口（以「个人学情分析」主题创建 Mia 会话）。
- 侧边栏新增学生「整体学情」入口（`BarChart3` 图标，仅学生角色）。
- 升级 `LearningInsightsPanel` 学生视图：新增「知识点掌握地图」区块，展示五值状态、判定依据（state_reason.why）、证据数与独立作答次数；状态与证据数据来自 `analyticsMyConceptStates`。
- 新增 API 方法：`analyticsMyEvidence / analyticsMyConceptStates / analyticsMyAllCourses / analyticsMyTrends`。
- 新增类型：`MasteryLevel / ConceptState / AnalyticsSnapshot / LearningTrend / CrossCourseAnalytics / MASTERY_LABELS`。

## 2. 任务书要求落实

### 单课程个人学情
- 学习概览：复用现有面板（学习事件/提问/反馈/测评分开，data_insufficient 提示）。
- 知识点掌握地图：新增，五值状态 + 判定依据 + 证据数 + 更新时间。
- 个人学习困难：现有面板「反复出现的疑问」「复习要点」+ 状态 needs_support 标记。
- 学习参与情况：现有面板按事件分类展示，明确行为≠掌握。
- 学习趋势：`analyticsMyTrends` 基于真实快照，无历史则 data_insufficient。
- Mia 个性化建议 + 对话：现有 `startCourseChat` +  Mia 工具取真实数据。

### 跨课程整体学情
- 全课程概览：课程数、证据数、各课程证据概览。
- 跨课程知识关联 / 前置不足：由 Mia 会话基于跨课程数据回答（工具取数，区分有证据结论与可能性）。
- 优势与不足：基于状态证据，非参与次数。
- 综合建议：Mia 会话给出，禁止仅凭相关性认定因果（Mia prompt 已有边界）。

### 数据读取规则
- 所有学生端点用 `ctx.user.id` 作为 student_id，**不信任前端传入**；course_id 经成员资格校验（`require_read_student`）。
- 跨课程只汇总该学生在课课程（`get_student_all_courses_evidence` 按 memberships 过滤）。

### 前端设计
- 延续简洁/现代/国际化风格；语义字号、Badge 色阶、无图表库堆砌；空状态与错误态齐备。

### 数据更新机制
- 优先读已有快照；无新证据不重复调模型（趋势读 `analytics_snapshots`，不重算）。
- 手动刷新按钮；展示生成时间。

## 3. 测试与验证

- 前端 `npm run build`（tsc + vite）通过，无类型错误。
- 后端学生端点鉴权测试（第二轮 `test_learning_analytics_api.py`）通过：未登录访问被拒；端点注册齐全。
- 数据隔离由 `learning_data_service` 测试覆盖（学生 A 数据不进入 B）。

## 4. 已知限制

- 跨课程"知识关联/前置不足"目前由 Mia 会话基于 `analyticsMyAllCourses` 证据在对话中回答，未做独立的图谱可视化（任务书要求先做稳定 ID 与必要关系，不做大图）。
- 前端无自动化测试框架（项目现状），以类型构建 + 后端 API 测试作为验证手段。
- 学情对话依赖 Mia 工具已授权（第二轮审计确认），未新增工具。

## 5. 进入第五轮条件

具备：学生端两层级页面、数据权限、空状态、Mia 对话入口、证据钻取均已实现并通过构建/API 测试。
