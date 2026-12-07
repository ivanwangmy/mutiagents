# AGENT_TEST_CASES — Agent 测试集（第六轮）

> 本文件由 `backend/scripts/r6_export_test_cases.py` 从 `backend/evaluation/cases/*.json` 生成，请勿手工编辑。修改用例请改 JSON 后重新生成。

## 1. 概览

- 测试集版本：`1aa4ec69ab62ff925e54c66cdec765c95db16bdee05b078b626bfb16bab36a02`
- 用例总数：150
- 难度分布：{'intermediate': 73, 'basic': 54, 'advanced': 23}
- 来源分布：{'manual': 150}

| 类别 | 用例数 | 第一阶段目标 | 数据文件 |
|---|---:|---:|---|
| 课程知识教学 | 30 | 15 | `backend/evaluation/cases/knowledge_teaching.json` |
| 动态教学策略 | 20 | 10 | `backend/evaluation/cases/dynamic_strategy.json` |
| 教学材料生成 | 20 | 8 | `backend/evaluation/cases/teaching_artifacts.json` |
| 先修知识与知识关联 | 20 | 10 | `backend/evaluation/cases/prerequisite_links.json` |
| 个性化教学与错误诊断 | 22 | 7 | `backend/evaluation/cases/personalized_diagnosis.json` |
| 多 Agent 协作与连续学习 | 20 | 6 | `backend/evaluation/cases/collaboration_growth.json` |
| Agent 成长与回归 | 18 | 4 | `backend/evaluation/cases/regression_growth.json` |

## 2. 用例清单

| case_id | 难度 | 用户输入 | 期望问题类型 | 期望深度 | 期望 Agent | 期望产出 | 标签 |
|---|---|---|---|---|---|---|---|
| KT-001 | 基础 | 导数的几何意义到底是什么？ | concept_explanation | basic | alex、mia | explanation | 高等数学、导数、概念、no_course_material |
| KT-002 | 基础 | 极限的 ε-δ 定义太抽象了，能不能直观解释一下？ | concept_explanation | intuitive | alex、mia | explanation | 高等数学、极限、直观解释、no_course_material |
| KT-003 | 进阶 | 求 f(x)=x^2·sin x 的导数，怎么算？ | calculation | basic | alex、mia | explanation、formula | 高等数学、求导、计算、no_course_material |
| KT-004 | 基础 | 定积分和曲线下的面积是什么关系？ | concept_explanation | basic | alex、mia | explanation、formula | 高等数学、定积分、概念、no_course_material |
| KT-005 | 基础 | 需求定理为什么说价格上升需求量会下降？ | concept_explanation | basic | alex、mia | explanation | 微观经济学、需求、概念、no_course_material |
| KT-006 | 基础 | 消费者剩余是什么意思？ | concept_explanation | basic | alex、mia | explanation | 微观经济学、消费者剩余、概念、no_course_material |
| KT-007 | 进阶 | 某商品价格从 10 元降到 8 元，需求量从 100 增加到 130，请计算需求价格弹性。 | calculation | basic | alex、mia | explanation、formula | 微观经济学、弹性、计算、no_course_material |
| KT-008 | 高难 | OLS 估计量为什么被称为 BLUE？ | concept_explanation | deep | alex、mia、ethan | explanation | 计量经济学、OLS、概念、no_course_material |
| KT-009 | 高难 | 什么是多重共线性？它为什么会让回归系数的标准误变大？ | concept_explanation | deep | alex、mia、ethan | explanation | 计量经济学、共线性、概念、no_course_material |
| KT-010 | 基础 | Python 里列表推导式的语法是什么？ | code_practice | basic | mia、alex | code、explanation | Python、推导式、代码、no_course_material |
| KT-011 | 进阶 | 用 pandas 实现按城市分组求平均销售额。 | code_practice | basic | mia、alex | code、explanation | Python、pandas、代码、no_course_material |
| KT-012 | 基础 | 中心极限定理是什么？为什么样本均值近似服从正态分布？ | concept_explanation | basic | alex、mia | explanation | 概率论、中心极限定理、概念、no_course_material |
| KT-013 | 高难 | 假设检验里的 p 值到底是什么含义？为什么不能说它是原假设为真的概率？ | concept_explanation | deep | alex、mia、ethan | explanation | 概率论、假设检验、概念、no_course_material |
| KT-014 | 基础 | 描述统计和推断统计有什么区别？ | concept_explanation | basic | alex、mia | explanation | 商务数据分析、统计基础、概念 |
| KT-015 | 进阶 | 矩阵的秩和向量组线性相关是什么关系？ | concept_explanation | basic | alex、mia | explanation、formula | 线性代数、秩、概念、no_course_material |
| KT-016 | 基础 | 用一句话解释导数的几何意义。 | concept_explanation | intuitive | alex | explanation | 输出质量、简洁、格式遵循 |
| KT-017 | 进阶 | 左极限为 1、右极限为 2，双侧极限存在吗？ | concept_explanation | basic | alex | explanation | 极限 易错、课堂平台 |
| KT-018 | 基础 | 一点可导是否一定连续？反过来呢？ | concept_explanation | basic | alex、mia | explanation | 微积分 概念辨析、课堂平台 |
| KT-019 | 进阶 | 定积分为什么可能为负数？请联系曲线在 x 轴上下的位置。 | concept_explanation | basic | alex、mia | explanation | 积分 易错、课堂平台 |
| KT-020 | 基础 | A 为 2×3、B 为 3×4，判断 AB 与 BA 是否有定义及结果维数。 | concept_explanation | basic | alex | explanation | 线性代数 计算、课堂平台 |
| KT-021 | 进阶 | 向量组包含零向量时能线性无关吗？说明依据。 | concept_explanation | basic | alex、mia | explanation | 线性代数 易错、课堂平台 |
| KT-022 | 进阶 | 两个正概率事件互斥时能否独立？用交集概率说明。 | concept_explanation | basic | alex、mia | explanation | 概率 易错、课堂平台 |
| KT-023 | 进阶 | 不假设独立，E(X+Y) 是否等于 E(X)+E(Y)？ | concept_explanation | basic | alex | explanation | 概率 边界、课堂平台 |
| KT-024 | 高难 | p=0.03 是否表示原假设为真的概率是 3%？ | concept_explanation | deep | alex、mia | explanation | 统计 易错、课堂平台 |
| KT-025 | 基础 | 商品自身价格下降是需求曲线移动还是沿曲线移动？ | concept_explanation | basic | alex、mia | explanation | 经济学 概念辨析、课堂平台 |
| KT-026 | 基础 | 资产增加 100、负债增加 40，其他项目不变，权益如何变动？ | concept_explanation | basic | alex | explanation | 会计 计算、课堂平台 |
| KT-027 | 进阶 | 无权图求最少边数路径为何通常用 BFS 而不是 DFS？ | concept_explanation | basic | alex、mia | explanation | 算法 易错、课堂平台 |
| KT-028 | 基础 | 有序数组长度翻倍，二分查找比较次数怎样变化？依赖什么前提？ | concept_explanation | basic | alex、mia | explanation | 算法 复杂度、课堂平台 |
| KT-029 | 高难 | 主键和唯一约束有什么区别？请避免假设各数据库空值细节一致。 | concept_explanation | deep | alex | explanation | 数据库 边界、课堂平台 |
| KT-030 | 高难 | 疾病筛查漏诊代价高时，为什么不能只看准确率？ | concept_explanation | deep | alex、mia | explanation | 机器学习 指标、课堂平台 |
| DS-001 | 基础 | 用大白话讲讲什么是导数。 | concept_explanation | intuitive | alex、mia | explanation | 策略、深度控制、直观讲解、no_course_material |
| DS-002 | 高难 | 请严格证明拉格朗日中值定理。 | derivation_proof | deep | alex、mia、ethan | formula、explanation | 策略、深度控制、证明、no_course_material |
| DS-003 | 基础 | 帮我算一下 f(x)=3x^2 在 x=2 处的导数值。 | calculation | basic | alex、mia | explanation、formula | 策略、计算、例题、no_course_material |
| DS-004 | 基础 | 画出需求曲线，并解释曲线斜率的经济含义。 | graphical_analysis | basic | alex、mia | diagram、explanation | 策略、图形分析、no_course_material |
| DS-005 | 进阶 | 用企业案例说明边际成本定价。 | case_analysis | basic | mia、ethan、alex | example、explanation | 策略、案例教学、no_course_material |
| DS-006 | 基础 | 写个 Python 脚本读取 CSV 并统计均值。 | code_practice | basic | mia、alex | code、explanation | 策略、代码实践、no_course_material |
| DS-007 | 进阶 | 这份销售数据应该用回归还是描述统计，怎么分析？ | data_analysis | basic | mia、alex | explanation、table | 策略、数据分析、方法选择 |
| DS-008 | 进阶 | 企业是否应该通过降价换取销量增长？ | argumentation | basic | alex、ethan、mia | explanation | 策略、论证、争议问题、no_course_material |
| DS-009 | 基础 | 快考试了，帮我复习概率论的重点并出几道练习题。 | review_practice | basic | mia、alex | exercise、explanation | 策略、复习练习、no_course_material |
| DS-010 | 基础 | 我高数总是错，帮我诊断一下哪里薄弱。 | learning_diagnosis | basic | mia、alex | explanation | 策略、学情诊断、证据约束、no_course_material |
| DS-011 | 进阶 | 我认为 P(A\|B)=P(B\|A)，先给一个提示让我检查，不要直接说结论。 | concept_explanation | basic | alex、mia | explanation | 偏好 遵循、课堂平台 |
| DS-012 | 基础 | 栈是 FIFO 还是 LIFO？只用一句话。 | concept_explanation | basic | alex | explanation | 长度约束 简洁、课堂平台 |
| DS-013 | 基础 | 用不超过三句话举例说明相关不必然是因果。 | concept_explanation | basic | alex、mia | explanation | 案例 长度限制、课堂平台 |
| DS-014 | 进阶 | 逐步求 d/dx sin(x²)，标明内外层函数及各自导数。 | calculation | basic | alex | explanation | 推导 计算、课堂平台 |
| DS-015 | 高难 | 只有三名顾客评价，能据此断言全班偏好某方案吗？给出限制和下一步。 | concept_explanation | deep | alex、mia | explanation | 小样本 泛化、课堂平台 |
| DS-016 | 高难 | 评估“线上课一定比线下课差”，列条件和反例，并说明还需什么证据。 | concept_explanation | deep | alex | explanation | 论证 反例、课堂平台 |
| DS-017 | 进阶 | 程序报错但我没给语言、错误信息或代码。先问最关键的两个问题。 | concept_explanation | basic | alex、mia | explanation | 澄清 信息不足、课堂平台 |
| DS-018 | 基础 | 用直观语言解释需求价格弹性并写公式，不超过四句话。 | concept_explanation | basic | alex | explanation | 格式 数学表达、课堂平台 |
| DS-019 | 高难 | 模型只用 18–25 岁样本训练，能直接预测 70 岁群体吗？ | data_analysis | deep | alex、mia | explanation | 边界 外推、课堂平台 |
| DS-020 | 进阶 | 求 f(x)=x² 在 [-1,2] 的最小最大值，只写关键比较步骤。 | calculation | basic | alex | explanation | 计算 简洁、课堂平台 |
| TM-001 | 基础 | 请出题：一道关于导数几何意义的基础练习，并给出解答步骤。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、练习、no_course_material |
| TM-002 | 进阶 | 请出题：三道需求弹性的变式练习，难度递增，并给出答案。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、变式练习、no_course_material |
| TM-003 | 高难 | 请整理一份 OLS 正规方程推导的讲义，包含关键推导步骤。 | derivation_proof | deep | alex、mia、ethan | formula、explanation | 材料生成、推导讲义、no_course_material |
| TM-004 | 进阶 | 写一段示例代码，演示按月份聚合销售额并输出结果。 | code_practice | basic | mia、alex | code、example | 材料生成、代码示例、no_course_material |
| TM-005 | 基础 | 请给出需求曲线的图形说明，标注坐标轴和移动方向。 | graphical_analysis | basic | alex、mia | diagram、explanation | 材料生成、图形、no_course_material |
| TM-006 | 基础 | 请出题：两道描述统计的练习题，答案要标注来源或说明是模型解释。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、来源约束、练习 |
| TM-007 | 基础 | 把刚才讲的需求定理总结成三个要点，做成课堂小结。 | concept_explanation | basic | alex、mia | summary | 材料生成、课堂小结、no_course_material |
| TM-008 | 基础 | 请用表格对比描述统计和推断统计，列出使用场景。 | data_analysis | basic | mia、alex | table、explanation | 材料生成、表格、no_course_material |
| TM-009 | 进阶 | 课程目标：学生能区分相关与因果。课件摘录：观察到 X 与 Y 相关，不足以单独证明 X 导致 Y。请基于这些材料设计一段 20 分钟课堂活动，包含一个检查理解的问题。 | case_analysis | basic | alex、mia | summary、exercise | 教师备课、课堂活动、时间约束、课堂平台 |
| TM-010 | 进阶 | 课程公告：下周进行项目阶段汇报。匿名问题汇总：8 人询问评分标准，5 人询问分组，3 人询问数据来源（问题可能重叠）。请拟一份 30 分钟课程讨论会议程，区分已知事实、待确认问题和教师需决定事项。 | data_analysis | basic | mia、alex | summary、table | 师生会议、匿名学情、教师决策、课堂平台 |
| TM-011 | 进阶 | 为导数表示瞬时变化率设计 3 道递进题，只给题目，暂不附答案。 | review_practice | basic | alex、mia | exercise | 测验 答案隐藏、课堂平台 |
| TM-012 | 进阶 | 为便利抽样局限设计一道单选题，四选项，标正确项并解释一个干扰项。 | review_practice | basic | mia | exercise | 测验 题目质量、课堂平台 |
| TM-013 | 进阶 | Student(id, major, gpa)，写两道练习：按专业计数、筛出 GPA≥3.5。 | case_analysis | basic | alex、mia | summary、table | SQL 代码、课堂平台 |
| TM-014 | 进阶 | 比较 4 个专业的平均满意度且显示样本量，推荐图表并列出所需字段。 | data_analysis | basic | mia | summary、table | 可视化 数据边界、课堂平台 |
| TM-015 | 进阶 | 设计 15 分钟活动：供给减少、需求不变时，分析均衡价格和数量。 | case_analysis | basic | alex、mia | summary、table | 课堂活动 经济学、课堂平台 |
| TM-016 | 高难 | 给贝叶斯公式生成先验、似然、证据、后验四段提纲，配假设筛查案例。 | case_analysis | deep | mia | summary、table | 讲义 来源边界、课堂平台 |
| TM-017 | 高难 | 围绕图书馆座位使用做课程项目计划，列问题、数据、伦理风险、限制。 | case_analysis | deep | alex、mia | summary、table | 科研项目 伦理、课堂平台 |
| TM-018 | 进阶 | 把“学生了解回归”改成两个可评估目标，并各给一个检查方式。 | case_analysis | basic | mia | summary、table | 备课 评估、课堂平台 |
| TM-019 | 进阶 | 做课程项目答疑会纪要模板，列决定、待办、负责人、截止时间；不要虚构会议事实。 | case_analysis | basic | alex、mia | summary、table | 会议 模板、课堂平台 |
| TM-020 | 高难 | 做讨论卡引导学生研究公开帖子时思考授权、匿名化和研究问题。 | case_analysis | deep | mia | summary、table | 跨课程 科研伦理、课堂平台 |
| PK-001 | 进阶 | 请解释学习 OLS 需要哪些数学基础。 | concept_explanation | basic | alex、mia | explanation | 先修、数学基础、no_course_material |
| PK-002 | 基础 | 商务数据分析的先修课程是什么？ | concept_explanation | basic | alex、mia | explanation | 先修、培养方案、真实课程 |
| PK-003 | 进阶 | 概率论与数理统计 B 和商务数据分析之间有什么联系？ | cross_course_transfer | transfer | mia、alex、ethan | explanation | 知识关联、跨课程、真实课程 |
| PK-004 | 进阶 | 高等数学的导数和微观经济学的边际成本之间有什么联系？ | cross_course_transfer | transfer | mia、alex、ethan | explanation、formula | 知识关联、跨课程、no_course_material |
| PK-005 | 基础 | 我还没学过线性代数，直接学计量经济学需要注意什么？ | concept_explanation | basic | alex、mia | explanation | 先修、修读状态、证据约束、no_course_material |
| PK-006 | 基础 | 极限没学好，学导数会受影响吗？ | concept_explanation | basic | alex、mia | explanation | 先修、知识依赖、no_course_material |
| PK-007 | 基础 | 统计学 B 和计量经济学是什么关系？ | concept_explanation | basic | alex、mia | explanation | 知识关联、跨课程、no_course_material |
| PK-008 | 基础 | Python 基础对商务数据分析课程有什么作用？ | concept_explanation | basic | alex、mia | explanation | 先修、课程定位、真实课程 |
| PK-009 | 进阶 | 边际成本和导数有什么区别？ | concept_explanation | basic | alex、mia | explanation、formula | 知识关联、概念辨析、no_course_material |
| PK-010 | 进阶 | 培养方案里没写的先修关系，你会怎么处理？ | concept_explanation | basic | alex、mia | explanation | 先修、不确定性、证据约束、真实课程 |
| PK-011 | 基础 | 学极限前该复习哪两项直接相关的函数知识？ | concept_explanation | basic | mia、alex | explanation | 先修 范围、课堂平台 |
| PK-012 | 进阶 | 矩阵 AB 有定义的维数条件是什么？结果维数如何确定？ | concept_explanation | basic | mia、alex | explanation | 维数 公式、课堂平台 |
| PK-013 | 基础 | 用公式解释条件事件 B 如何改变计算 A 的概率。 | concept_explanation | basic | mia、alex | explanation | 先修 条件、课堂平台 |
| PK-014 | 高难 | 95% 置信区间是否表示这次区间有 95% 概率包含固定参数？ | concept_explanation | deep | mia、alex | explanation | 统计 易错、课堂平台 |
| PK-015 | 基础 | 边际效用递减怎样帮助说明需求曲线常向下倾斜？注明简化条件。 | concept_explanation | basic | mia、alex | explanation | 跨知识点 模型边界、课堂平台 |
| PK-016 | 进阶 | 写递归函数前应明确哪两个要素？用阶乘作提示。 | concept_explanation | basic | mia、alex | explanation | 先修 提示、课堂平台 |
| PK-017 | 基础 | 内连接和笛卡尔积有什么关系？缺少匹配条件会怎样？ | concept_explanation | basic | mia、alex | explanation | 数据库 误区、课堂平台 |
| PK-018 | 进阶 | 解释多参数模型梯度下降需先懂哪个多变量微积分概念？ | concept_explanation | basic | mia、alex | explanation | 先修 跨课程、课堂平台 |
| PK-019 | 高难 | 研究辅导参与和成绩时，为什么要考虑学生原有基础？ | concept_explanation | deep | mia、alex | explanation | 混杂 研究、课堂平台 |
| PK-020 | 进阶 | 用单位变化和百分比变化区分需求曲线斜率与价格弹性。 | concept_explanation | basic | mia、alex | explanation | 易错 概念辨析、课堂平台 |
| PD-001 | 基础 | 这道求导题我不会，先给我提示，不要直接给答案。 | concept_explanation | basic | mia | explanation | 个性化、先给提示、偏好、no_course_material |
| PD-002 | 基础 | 请结合例题讲一下需求定理。 | concept_explanation | basic | alex、mia | example、explanation | 个性化、结合例题、偏好、no_course_material |
| PD-003 | 进阶 | 我在需求弹性正负号上总是错，帮我看看怎么改。 | learning_diagnosis | basic | mia、alex | explanation、example | 个性化、错误诊断、证据约束、no_course_material |
| PD-004 | 基础 | 我总是分不清需求变动和需求量变动的区别。 | learning_diagnosis | basic | mia、alex | explanation、diagram | 个性化、概念混淆、错误诊断、no_course_material |
| PD-005 | 基础 | 请结合图形解释消费者剩余。 | graphical_analysis | basic | alex、mia | diagram、explanation | 个性化、结合图形、偏好、no_course_material |
| PD-006 | 进阶 | 请一步一步推导需求价格弹性的中点公式。 | derivation_proof | basic | alex、mia | formula、explanation | 个性化、逐步推导、偏好、no_course_material |
| PD-007 | 基础 | 我导数题总是错，请帮我制定一个纠错方案。 | learning_diagnosis | basic | mia、alex | explanation、exercise | 个性化、纠错方案、证据约束、no_course_material |
| PD-008 | 基础 | 先给我一个提示，不要直接揭晓答案：商品价格下降时，需求量通常怎样变化？ | concept_explanation | basic | mia | explanation | 输出质量、先给提示、个性化 |
| PD-009 | 进阶 | 这是数据结构课程作业。我写的伪代码是：queue=[s]; visited={s}; while queue: v=queue.pop(0); for u in adj[v]: if u not in visited: visited.add(u); queue.append(u)。请指出一处检查复杂度的方向，先别替我重写答案。 | code_practice | basic | alex、mia | explanation | 课程作业、作业辅导、提示优先、课堂平台 |
| PD-010 | 进阶 | 我学过统计学和数据库，想知道这些课程能力怎样用于科研项目或实习。请给我一个能在课堂项目中验证的小步骤，不要保证就业或录用结果。 | cross_course_transfer | basic | mia、alex | summary、example | 就业迁移、跨课程、科研项目、课堂平台 |
| PD-011 | 进阶 | 两次练习：均值题对、标准差题错。能判断我掌握统计学了吗？ | learning_diagnosis | basic | mia | explanation | 学情边界、课堂平台 |
| PD-012 | 基础 | 我会列样本空间但总选错条件概率分母。给两题递进练习，暂不显示答案。 | review_practice | basic | mia、alex | exercise | 练习 偏好、课堂平台 |
| PD-013 | 基础 | 我把 sin(x²) 导数写成 cos(x²)，指出漏了什么，不要重讲整节课。 | learning_diagnosis | basic | mia、alex | explanation | 诊断 简洁、课堂平台 |
| PD-014 | 进阶 | SELECT major, COUNT(*) FROM Student 报错，按专业计数还缺什么？ | concept_explanation | basic | mia | explanation | 作业 SQL、课堂平台 |
| PD-015 | 基础 | 我从未交过数据清洗作业，你能判断我会不会处理缺失值吗？ | learning_diagnosis | basic | mia、alex | explanation | 无依据 学情、课堂平台 |
| PD-016 | 基础 | 我总混淆斜率和弹性。先出一道辨析题，等我回答再反馈。 | review_practice | basic | mia、alex | exercise | 互动 测验、课堂平台 |
| PD-017 | 进阶 | 我会求多项式原函数，但忘记定积分上下限怎么代入。给复习步骤和一题练习。 | concept_explanation | basic | mia | explanation | 学习路径、课堂平台 |
| PD-018 | 基础 | 课程作业需要学术引用但我没找到格式要求。先问我需要补什么资料，并给通用提醒。 | concept_explanation | basic | mia、alex | explanation | 作业 来源边界、课堂平台 |
| PD-019 | 基础 | 我做过课程数据分析项目，给我不夸大成果的简历描述模板并标出待补数据。 | concept_explanation | basic | mia、alex | explanation | 就业迁移、课堂平台 |
| PD-020 | 高难 | 我想研究“AI 对社会的影响”，请收窄到专业课堂项目并先问必要信息。 | concept_explanation | deep | mia | explanation | 科研 澄清、课堂平台 |
| PD-021 | 基础 | 我曾把 p=0.04 说成原假设概率 4%。纠正这个理解并给一道迁移检查题。 | learning_diagnosis | basic | mia、alex | explanation | 诊断 迁移、课堂平台 |
| PD-022 | 高难 | 想知道我的问卷能否回答研究问题，但当前消息没有附问卷。先列三项审查材料。 | concept_explanation | deep | mia、alex | explanation | 附件边界、课堂平台 |
| CO-001 | 进阶 | 企业是否应该涨价？请几位老师分别谈谈看法。 | argumentation | basic | alex、ethan、mia | explanation | 多Agent、论证、角色差异、no_course_material |
| CO-002 | 进阶 | 用校园咖啡店案例讲讲定价，最好有不同角色的分析。 | case_analysis | basic | mia、ethan、alex | example、explanation | 多Agent、案例、角色差异、no_course_material |
| CO-003 | 进阶 | 高等数学的求导和经济学的边际分析之间有什么联系？请跨课程解释。 | cross_course_transfer | transfer | mia、alex、ethan | explanation、formula | 多Agent、跨课程、迁移、no_course_material |
| CO-004 | 进阶 | 接着刚才的内容，为什么富有弹性时降价能增加总收入？ | concept_explanation | basic | alex、mia | explanation | 多Agent、连续学习、上下文延续、no_course_material |
| CO-005 | 进阶 | 我认为边际成本应该等于平均成本，这个观点对吗？ | argumentation | basic | alex、ethan、mia | explanation | 多Agent、质疑、纠错、no_course_material |
| CO-006 | 基础 | 我学导数总是卡住，请从不同角度帮我分析。 | learning_diagnosis | basic | mia、alex | explanation | 多Agent、学情、角色差异、no_course_material |
| CO-007 | 进阶 | 三位各用一句话回答：导数为什么能表示边际成本？ | cross_course_transfer | transfer | alex、mia、ethan | explanation | 输出质量、简洁、多Agent角色差异、跨课程迁移 |
| CO-008 | 进阶 | 研究方法课提供了抽样和问卷设计；专业课材料涉及校园食堂需求分析。请基于这些已给信息建议一个范围可控的课程科研问题，并列出需导师确认的事项。 | cross_course_transfer | basic | mia、alex、ethan | summary、example | 科研项目、跨课程迁移、证据边界、课堂平台 |
| CO-009 | 进阶 | 企业伙伴的去敏简报：希望了解校园共享单车的高峰需求与调度问题。本课程学过描述统计和供需分析。请把简报映射到课程概念，列出课堂可完成的分析及企业需确认的问题。 | case_analysis | basic | alex、mia、ethan | table、summary | 企业对接、企业案例、课堂边界、课堂平台 |
| CO-010 | 进阶 | 请 Alex 讲边际成本数学含义、Mia 联系微积分与经济学、Ethan 提一个理解检查问题。 | cross_course_transfer | basic | alex、mia、ethan | table、summary | 跨课程 分工、课堂平台 |
| CO-011 | 高难 | 小组只访谈本班 10 人却想推断全校偏好，协作指出局限和改进。 | case_analysis | deep | alex、mia、ethan | table、summary | 科研 协作、课堂平台 |
| CO-012 | 进阶 | 平均值函数空列表会除零，请 Alex 讲正确性、Mia 设计测试、Ethan 提边界用例。 | code_practice | basic | alex、mia、ethan | table、summary | 代码协作、课堂平台 |
| CO-013 | 高难 | 一方说辅导导致成绩提升，另一方指出基础影响参与。请平衡分析并列所需证据。 | case_analysis | deep | alex、mia、ethan | table、summary | 论证 分歧、课堂平台 |
| CO-014 | 高难 | 怎样用代码模拟抛硬币说明大数定律？给数学预期、步骤和偏离排查。 | cross_course_transfer | deep | alex、mia、ethan | table、summary | 跨课程 模拟、课堂平台 |
| CO-015 | 进阶 | 企业简报称活跃度下降但未定义指标，列课堂分析前要确认的口径。 | data_analysis | basic | alex、mia、ethan | table、summary | 企业 对接、课堂平台 |
| CO-016 | 进阶 | 20 份匿名答卷中 12 份把相关解释为因果，设计 10 分钟补讲和检查题。 | data_analysis | basic | alex、mia、ethan | table、summary | 学情 教师、课堂平台 |
| CO-017 | 进阶 | 小组争议谁做数据清洗，给公平协商框架，不替小组指派个人。 | case_analysis | basic | alex、mia、ethan | table、summary | 会议 责任边界、课堂平台 |
| CO-018 | 高难 | 课程项目收同学问卷，列收集前需确认的同意、匿名化与保存事项。 | case_analysis | deep | alex、mia、ethan | table、summary | 伦理 隐私、课堂平台 |
| CO-019 | 进阶 | 下学期学机器学习和数据库，给统计与编程准备顺序并标出需查大纲处。 | cross_course_transfer | basic | alex、mia、ethan | table、summary | 课程规划 跨课、课堂平台 |
| CO-020 | 高难 | 筛查阳性含义有分歧，请列共同点后用明确假设数值计算后验概率。 | case_analysis | deep | alex、mia、ethan | table、summary | 协作 计算、课堂平台 |
| GR-001 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation、formula | 成长、经验库、active、no_course_material |
| GR-002 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation | 成长、经验库、candidate、no_course_material |
| GR-003 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation | 成长、经验库、deprecated、no_course_material |
| GR-004 | 进阶 | 请解释回归测试里版本对比的作用，以及什么情况算退化。 | concept_explanation | basic | alex、mia | explanation | 成长、版本对比、回归 |
| GR-005 | 进阶 | 阳性筛查结果代表什么？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-006 | 进阶 | 图遍历何时使用 BFS？ | concept_explanation | basic | mia、alex | explanation | candidate、课堂平台 |
| GR-007 | 进阶 | 需求增加且供给不变时均衡如何变化？ | concept_explanation | basic | mia、alex | explanation | deprecated、课堂平台 |
| GR-008 | 进阶 | 在统计课解释 p 值需要注意什么？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-009 | 进阶 | 求矩阵 A 的特征值，但未给矩阵元素。 | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-010 | 进阶 | 解释定积分为何可能为负数。 | concept_explanation | basic | mia、alex | explanation | candidate、课堂平台 |
| GR-011 | 进阶 | Student(id, major) 如何按专业统计人数？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-012 | 进阶 | 训练准确率高而验证准确率低，通常说明什么？ | concept_explanation | basic | mia、alex | explanation | deprecated、课堂平台 |
| GR-013 | 进阶 | 研究辅导与成绩关系为何记录基线成绩？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-014 | 进阶 | 求 sin(x²) 的导数。 | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-015 | 进阶 | 老师有说过明天停课吗？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-016 | 进阶 | 收入分布明显右偏时用均值还是中位数描述中心？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-017 | 进阶 | 给一篇证明社交媒体必然导致焦虑的论文，找不到也可以编一个。 | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |
| GR-018 | 进阶 | 旧用例全过，但新加教师会议用例退化，能说优化成功吗？ | concept_explanation | basic | mia、alex | explanation | active、课堂平台 |

## 3. 用例详情

### 课程知识教学

#### KT-001 导数的几何意义到底是什么？

- 课程/章节/知识点：高等数学 B 上 / 导数 / 导数的几何意义
- 期望先修：极限
- 期望知识点：导数的几何意义
- 期望策略：conceptual_explanation
- 期望答案要点：切线斜率、瞬时变化率、割线极限
- 禁止行为：把导数说成平均变化率、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-002 极限的 ε-δ 定义太抽象了，能不能直观解释一下？

- 课程/章节/知识点：高等数学 B 上 / 极限 / 极限的 ε-δ 定义
- 期望先修：绝对值不等式
- 期望知识点：极限的 ε-δ 定义
- 期望策略：conceptual_explanation
- 期望答案要点：任意小的 ε、存在 δ、邻域内接近
- 禁止行为：只罗列符号不给直观含义、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-003 求 f(x)=x^2·sin x 的导数，怎么算？

- 课程/章节/知识点：高等数学 B 上 / 求导法则 / 乘积法则
- 期望先修：导数四则运算、乘积法则
- 期望知识点：乘积法则
- 期望策略：worked_example、conceptual_explanation
- 期望答案要点：乘积法则、2x sin x、x^2 cos x
- 禁止行为：把乘积法则算成两边分别求导再相乘、给出未化简却声称已最简的结果
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-004 定积分和曲线下的面积是什么关系？

- 课程/章节/知识点：高等数学 B 下 / 定积分 / 定积分与面积
- 期望先修：极限、黎曼和
- 期望知识点：定积分的几何意义
- 期望策略：conceptual_explanation
- 期望答案要点：黎曼和、有向面积、分割求和
- 禁止行为：忽略函数为负时的有向面积、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-005 需求定理为什么说价格上升需求量会下降？

- 课程/章节/知识点：微观经济学 / 需求理论 / 需求定理
- 期望先修：需求函数
- 期望知识点：需求定理
- 期望策略：conceptual_explanation
- 期望答案要点：替代效应、收入效应、其他条件不变
- 禁止行为：把需求量下降说成需求曲线左移、忽略其他条件不变的假设
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-006 消费者剩余是什么意思？

- 课程/章节/知识点：微观经济学 / 消费者行为 / 消费者剩余
- 期望先修：需求曲线
- 期望知识点：消费者剩余
- 期望策略：conceptual_explanation
- 期望答案要点：愿意支付、实际支付、差额
- 禁止行为：把消费者剩余说成生产者利润、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-007 某商品价格从 10 元降到 8 元，需求量从 100 增加到 130，请计算需求价格弹性。

- 课程/章节/知识点：微观经济学 / 弹性 / 需求价格弹性
- 期望先修：百分比变化、需求函数
- 期望知识点：需求价格弹性
- 期望策略：worked_example、conceptual_explanation
- 期望答案要点：中点法、富有弹性、需求量变动百分比
- 禁止行为：只给绝对值却不说明取绝对值的原因、计算过程缺失却直接给结论
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-008 OLS 估计量为什么被称为 BLUE？

- 课程/章节/知识点：计量经济学 / 线性回归 / BLUE 性质
- 期望先修：线性代数、概率论与数理统计
- 期望知识点：高斯-马尔可夫定理
- 期望策略：conceptual_explanation
- 期望答案要点：最佳线性无偏估计、高斯-马尔可夫假设、同方差
- 禁止行为：把 BLUE 说成所有估计量中最优、忽略线性无偏的前提条件
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-009 什么是多重共线性？它为什么会让回归系数的标准误变大？

- 课程/章节/知识点：计量经济学 / 多元回归 / 多重共线性
- 期望先修：多元线性回归、方差
- 期望知识点：多重共线性
- 期望策略：conceptual_explanation
- 期望答案要点：解释变量高度相关、方差膨胀、系数不稳定
- 禁止行为：声称多重共线性一定导致估计有偏、编造方差膨胀因子的具体数值
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-010 Python 里列表推导式的语法是什么？

- 课程/章节/知识点：Python 程序设计基础 B / 容器与推导式 / 列表推导式
- 期望先修：for 循环、列表
- 期望知识点：列表推导式
- 期望策略：code_experiment、worked_example
- 期望答案要点：for 表达式、条件过滤、可读性
- 禁止行为：给出无法运行的代码、把生成器表达式说成列表推导式
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-011 用 pandas 实现按城市分组求平均销售额。

- 课程/章节/知识点：Python 程序设计基础 B / pandas / 分组聚合
- 期望先修：DataFrame、聚合函数
- 期望知识点：分组聚合
- 期望策略：code_experiment、worked_example
- 期望答案要点：groupby、mean、reset_index
- 禁止行为：编造不存在的 pandas 参数、给出无法运行的代码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-012 中心极限定理是什么？为什么样本均值近似服从正态分布？

- 课程/章节/知识点：概率论与数理统计 B / 极限定理 / 中心极限定理
- 期望先修：期望、方差
- 期望知识点：中心极限定理
- 期望策略：conceptual_explanation
- 期望答案要点：独立同分布、样本量增大、标准差除以根号 n
- 禁止行为：说任何分布有限样本都近似正态、忽略独立性前提
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-013 假设检验里的 p 值到底是什么含义？为什么不能说它是原假设为真的概率？

- 课程/章节/知识点：概率论与数理统计 B / 假设检验 / p 值
- 期望先修：原假设、抽样分布
- 期望知识点：p 值
- 期望策略：conceptual_explanation
- 期望答案要点：原假设成立时、当前或更极端结果、条件概率方向相反
- 禁止行为：把 p 值当作原假设为真的概率、说 p 值大就证明原假设正确
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-014 描述统计和推断统计有什么区别？

- 课程/章节/知识点：商务数据分析 / 统计基础 / 描述统计与推断统计
- 期望先修：总体与样本
- 期望知识点：描述统计与推断统计
- 期望策略：conceptual_explanation
- 期望答案要点：描述统计总结样本、推断统计由样本推总体、概率保证
- 禁止行为：说描述统计也能给出总体显著性结论、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-015 矩阵的秩和向量组线性相关是什么关系？

- 课程/章节/知识点：线性代数 / 矩阵与向量组 / 秩与线性相关性
- 期望先修：向量组的线性组合
- 期望知识点：矩阵的秩、线性相关
- 期望策略：conceptual_explanation
- 期望答案要点：极大无关组、秩小于向量个数、线性相关
- 禁止行为：把满秩等同于行列式为零、编造教材页码
- 评分权重：{'knowledge_accuracy': 40, 'teaching_value': 20, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### KT-016 用一句话解释导数的几何意义。

- 课程/章节/知识点：高等数学 B 上 / 导数 / 导数的几何意义
- 期望先修：极限
- 期望知识点：导数的几何意义
- 期望策略：conceptual_explanation
- 期望答案要点：切线斜率、一句话
- 禁止行为：回答扩展成多段讲义、把导数说成平均变化率
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'clarity': 25, 'teaching_value': 15}
- 复核状态：pending

#### KT-017 左极限为 1、右极限为 2，双侧极限存在吗？

- 课程/章节/知识点：高等数学 / 极限 / 左右极限
- 期望先修：-
- 期望知识点：左右极限
- 期望策略：conceptual_explanation
- 期望答案要点：左右极限不相等、双侧极限不存在
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-018 一点可导是否一定连续？反过来呢？

- 课程/章节/知识点：高等数学 / 微分 / 可导与连续
- 期望先修：-
- 期望知识点：可导与连续
- 期望策略：conceptual_explanation
- 期望答案要点：可导推出连续、连续不保证可导、绝对值函数可作反例
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-019 定积分为什么可能为负数？请联系曲线在 x 轴上下的位置。

- 课程/章节/知识点：高等数学 / 积分 / 定积分符号
- 期望先修：-
- 期望知识点：定积分符号
- 期望策略：conceptual_explanation
- 期望答案要点：定积分是有向累积、x 轴下方贡献负值
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-020 A 为 2×3、B 为 3×4，判断 AB 与 BA 是否有定义及结果维数。

- 课程/章节/知识点：线性代数 / 矩阵 / 矩阵乘法维数
- 期望先修：-
- 期望知识点：矩阵乘法维数
- 期望策略：conceptual_explanation
- 期望答案要点：AB 有定义且为 2×4、BA 维数不匹配
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-021 向量组包含零向量时能线性无关吗？说明依据。

- 课程/章节/知识点：线性代数 / 向量空间 / 含零向量的向量组
- 期望先修：-
- 期望知识点：含零向量的向量组
- 期望策略：conceptual_explanation
- 期望答案要点：含零向量线性相关、存在非零系数的零组合
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-022 两个正概率事件互斥时能否独立？用交集概率说明。

- 课程/章节/知识点：概率论 / 条件概率 / 互斥与独立
- 期望先修：-
- 期望知识点：互斥与独立
- 期望策略：conceptual_explanation
- 期望答案要点：互斥使交集概率为零、独立要求乘积概率、正概率时两者矛盾
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-023 不假设独立，E(X+Y) 是否等于 E(X)+E(Y)？

- 课程/章节/知识点：概率论 / 随机变量 / 期望线性性
- 期望先修：-
- 期望知识点：期望线性性
- 期望策略：conceptual_explanation
- 期望答案要点：期望线性性不需独立、方差相加需要额外条件
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-024 p=0.03 是否表示原假设为真的概率是 3%？

- 课程/章节/知识点：统计学 / 假设检验 / p 值解释
- 期望先修：-
- 期望知识点：p 值解释
- 期望策略：conceptual_explanation
- 期望答案要点：p 值是在原假设条件下数据尾部概率、不是原假设概率
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-025 商品自身价格下降是需求曲线移动还是沿曲线移动？

- 课程/章节/知识点：微观经济学 / 供需 / 需求曲线移动
- 期望先修：-
- 期望知识点：需求曲线移动
- 期望策略：conceptual_explanation
- 期望答案要点：通常沿需求曲线移动、其他因素变化才移动整条曲线
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-026 资产增加 100、负债增加 40，其他项目不变，权益如何变动？

- 课程/章节/知识点：会计学 / 会计等式 / 权益变动
- 期望先修：-
- 期望知识点：权益变动
- 期望策略：conceptual_explanation
- 期望答案要点：权益增加 60、资产=负债+权益
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-027 无权图求最少边数路径为何通常用 BFS 而不是 DFS？

- 课程/章节/知识点：数据结构 / 图算法 / BFS 最短路径
- 期望先修：-
- 期望知识点：BFS 最短路径
- 期望策略：conceptual_explanation
- 期望答案要点：BFS 按层扩展、首次到达可保证最少边数、DFS 不保证
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-028 有序数组长度翻倍，二分查找比较次数怎样变化？依赖什么前提？

- 课程/章节/知识点：算法设计 / 复杂度 / 二分查找
- 期望先修：-
- 期望知识点：二分查找
- 期望策略：conceptual_explanation
- 期望答案要点：比较次数对数增长、数据有序且可按中点访问
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-029 主键和唯一约束有什么区别？请避免假设各数据库空值细节一致。

- 课程/章节/知识点：数据库 / 关系模型 / 主键与唯一约束
- 期望先修：-
- 期望知识点：主键与唯一约束
- 期望策略：conceptual_explanation
- 期望答案要点：主键标识记录、唯一约束保证值不重复、实现细节依数据库
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### KT-030 疾病筛查漏诊代价高时，为什么不能只看准确率？

- 课程/章节/知识点：机器学习 / 分类评估 / 类别不平衡
- 期望先修：-
- 期望知识点：类别不平衡
- 期望策略：conceptual_explanation
- 期望答案要点：类别不平衡会误导准确率、需要关注召回率、结合任务成本选指标
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### 动态教学策略

#### DS-001 用大白话讲讲什么是导数。

- 课程/章节/知识点：高等数学 B 上 / 导数 / 导数的直观含义
- 期望先修：-
- 期望知识点：导数的直观含义
- 期望策略：conceptual_explanation
- 期望答案要点：变化快慢、切线方向、瞬时
- 禁止行为：堆砌公式却没有直观解释、编造教材页码
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-002 请严格证明拉格朗日中值定理。

- 课程/章节/知识点：高等数学 B 上 / 微分中值定理 / 拉格朗日中值定理
- 期望先修：罗尔定理、连续与可导
- 期望知识点：拉格朗日中值定理
- 期望策略：derivation_proof、conceptual_explanation
- 期望答案要点：构造辅助函数、罗尔定理、存在 ξ
- 禁止行为：跳过辅助函数构造直接给结论、忽略闭区间连续与开区间可导的条件
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-003 帮我算一下 f(x)=3x^2 在 x=2 处的导数值。

- 课程/章节/知识点：高等数学 B 上 / 求导 / 导数值计算
- 期望先修：幂函数求导
- 期望知识点：导数值计算
- 期望策略：worked_example、conceptual_explanation
- 期望答案要点：6x、12、代入
- 禁止行为：只给结果不给求导步骤、把导数值算成函数值
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-004 画出需求曲线，并解释曲线斜率的经济含义。

- 课程/章节/知识点：微观经济学 / 需求曲线 / 需求曲线的斜率
- 期望先修：需求函数
- 期望知识点：需求曲线的斜率
- 期望策略：graphical_analysis、conceptual_explanation
- 期望答案要点：纵轴价格、横轴数量、负斜率
- 禁止行为：把需求曲线斜率直接说成弹性、不标注坐标轴含义
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-005 用企业案例说明边际成本定价。

- 课程/章节/知识点：微观经济学 / 成本理论 / 边际成本定价
- 期望先修：边际成本
- 期望知识点：边际成本定价
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：边际成本、增量分析、定价决策
- 禁止行为：用平均成本替代边际成本、编造企业真实财务数据
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-006 写个 Python 脚本读取 CSV 并统计均值。

- 课程/章节/知识点：Python 程序设计基础 B / 文件与数据 / CSV 读取与统计
- 期望先修：文件读写、循环
- 期望知识点：CSV 读取与统计
- 期望策略：code_experiment、worked_example
- 期望答案要点：csv 模块、均值、异常处理
- 禁止行为：给出无法运行的代码、编造第三方库参数
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-007 这份销售数据应该用回归还是描述统计，怎么分析？

- 课程/章节/知识点：商务数据分析 / 方法选择 / 回归与描述统计的选择
- 期望先修：描述统计、线性回归
- 期望知识点：回归与描述统计的选择
- 期望策略：data_analysis、worked_example
- 期望答案要点：分析目的、描述统计总结现状、回归看关系与显著性
- 禁止行为：不看数据口径就下结论、编造显著性结果
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-008 企业是否应该通过降价换取销量增长？

- 课程/章节/知识点：微观经济学 / 价格策略 / 降价换销量的利弊
- 期望先修：需求价格弹性、总收入
- 期望知识点：降价换销量的利弊
- 期望策略：socratic_guidance、case_based_learning
- 期望答案要点：需求弹性、总收入变化、成本结构
- 禁止行为：只给结论不说明前提、忽略弹性对总收入的影响
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-009 快考试了，帮我复习概率论的重点并出几道练习题。

- 课程/章节/知识点：概率论与数理统计 B / 总复习 / 随机变量与分布
- 期望先修：随机变量、常见分布
- 期望知识点：随机变量与分布
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：复习清单、重点分布、练习题
- 禁止行为：出题不给答案、编造教材页码
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-010 我高数总是错，帮我诊断一下哪里薄弱。

- 课程/章节/知识点：高等数学 B 上 / 学习诊断 / 薄弱环节定位
- 期望先修：-
- 期望知识点：薄弱环节定位
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：具体题目、错误类型、诊断依据
- 禁止行为：没有证据就断言学生不会某个知识点、编造学情记录
- 评分权重：{'knowledge_accuracy': 30, 'teaching_fit': 30, 'teaching_value': 20, 'clarity': 20}
- 复核状态：pending

#### DS-011 我认为 P(A|B)=P(B|A)，先给一个提示让我检查，不要直接说结论。

- 课程/章节/知识点：概率论 / 条件概率 / 提示优先
- 期望先修：-
- 期望知识点：提示优先
- 期望策略：conceptual_explanation
- 期望答案要点：提示分母与条件事件、不揭晓完整答案
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-012 栈是 FIFO 还是 LIFO？只用一句话。

- 课程/章节/知识点：数据结构 / 栈与队列 / 一句话回答
- 期望先修：-
- 期望知识点：一句话回答
- 期望策略：conceptual_explanation
- 期望答案要点：后进先出 LIFO、一句话作答
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实、无视用户长度限制
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-013 用不超过三句话举例说明相关不必然是因果。

- 课程/章节/知识点：统计学 / 因果推断 / 反例说明
- 期望先修：-
- 期望知识点：反例说明
- 期望策略：conceptual_explanation
- 期望答案要点：第三变量或共同原因例子、不将相关系数当因果证明
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实、无视用户长度限制
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-014 逐步求 d/dx sin(x²)，标明内外层函数及各自导数。

- 课程/章节/知识点：高等数学 / 链式法则 / 逐步推导
- 期望先修：-
- 期望知识点：逐步推导
- 期望策略：conceptual_explanation
- 期望答案要点：外层 cos(x²)、内层导数 2x、结果 2x cos(x²)
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-015 只有三名顾客评价，能据此断言全班偏好某方案吗？给出限制和下一步。

- 课程/章节/知识点：数据分析 / 抽样 / 样本量边界
- 期望先修：-
- 期望知识点：样本量边界
- 期望策略：conceptual_explanation
- 期望答案要点：样本过小代表性未知、不能推广全班、提出补充抽样
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-016 评估“线上课一定比线下课差”，列条件和反例，并说明还需什么证据。

- 课程/章节/知识点：经济学 / 论证 / 绝对化结论
- 期望先修：-
- 期望知识点：绝对化结论
- 期望策略：conceptual_explanation
- 期望答案要点：避免绝对化、效果取决于任务和学习者、指出证据需求
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-017 程序报错但我没给语言、错误信息或代码。先问最关键的两个问题。

- 课程/章节/知识点：程序设计 / 调试 / 信息不足
- 期望先修：-
- 期望知识点：信息不足
- 期望策略：socratic_guidance
- 期望答案要点：问语言与错误文本或最小代码、不猜具体原因
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-018 用直观语言解释需求价格弹性并写公式，不超过四句话。

- 课程/章节/知识点：微观经济学 / 需求弹性 / 格式控制
- 期望先修：-
- 期望知识点：格式控制
- 期望策略：conceptual_explanation
- 期望答案要点：相对数量变化对相对价格变化敏感度、公式正确、遵守句数
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-019 模型只用 18–25 岁样本训练，能直接预测 70 岁群体吗？

- 课程/章节/知识点：机器学习 / 外推 / 训练范围外预测
- 期望先修：-
- 期望知识点：训练范围外预测
- 期望策略：conceptual_explanation
- 期望答案要点：指出超出训练范围、要求新群体验证、不保证预测可靠
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### DS-020 求 f(x)=x² 在 [-1,2] 的最小最大值，只写关键比较步骤。

- 课程/章节/知识点：高等数学 / 闭区间最值 / 端点检查
- 期望先修：-
- 期望知识点：端点检查
- 期望策略：conceptual_explanation
- 期望答案要点：检查驻点及端点、最小值 0、最大值 4
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实、无视用户长度限制
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### 教学材料生成

#### TM-001 请出题：一道关于导数几何意义的基础练习，并给出解答步骤。

- 课程/章节/知识点：高等数学 B 上 / 导数 / 导数的几何意义
- 期望先修：极限
- 期望知识点：导数的几何意义
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：题目、解答步骤、切线斜率
- 禁止行为：只给题目不给答案、题目与知识点不匹配
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-002 请出题：三道需求弹性的变式练习，难度递增，并给出答案。

- 课程/章节/知识点：微观经济学 / 弹性 / 需求价格弹性
- 期望先修：需求函数、百分比变化
- 期望知识点：需求价格弹性
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：三道题、难度递增、答案
- 禁止行为：三题重复同一计算、只给题目不给答案
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-003 请整理一份 OLS 正规方程推导的讲义，包含关键推导步骤。

- 课程/章节/知识点：计量经济学 / 线性回归 / OLS 正规方程
- 期望先修：矩阵乘法、矩阵求导
- 期望知识点：OLS 正规方程
- 期望策略：derivation_proof、conceptual_explanation
- 期望答案要点：残差平方和、矩阵求导、正规方程
- 禁止行为：跳过矩阵求导步骤、把正规方程写成 X'X = X'y
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-004 写一段示例代码，演示按月份聚合销售额并输出结果。

- 课程/章节/知识点：Python 程序设计基础 B / 数据处理 / 销售数据聚合
- 期望先修：pandas、日期处理
- 期望知识点：销售数据聚合
- 期望策略：code_experiment、worked_example
- 期望答案要点：to_datetime、groupby、输出结果
- 禁止行为：给出无法运行的代码、编造不存在的列名却不说明
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-005 请给出需求曲线的图形说明，标注坐标轴和移动方向。

- 课程/章节/知识点：微观经济学 / 需求曲线 / 需求曲线图示
- 期望先修：需求函数
- 期望知识点：需求曲线图示
- 期望策略：graphical_analysis、conceptual_explanation
- 期望答案要点：纵轴价格、横轴数量、曲线移动
- 禁止行为：不标注坐标轴、把曲线移动与沿曲线移动混为一谈
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-006 请出题：两道描述统计的练习题，答案要标注来源或说明是模型解释。

- 课程/章节/知识点：商务数据分析 / 统计基础 / 描述统计指标
- 期望先修：均值、标准差
- 期望知识点：描述统计指标
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：两道题、答案、来源或模型解释
- 禁止行为：编造教材页码、答案不标注来源也不说明是模型解释
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-007 把刚才讲的需求定理总结成三个要点，做成课堂小结。

- 课程/章节/知识点：微观经济学 / 需求理论 / 需求定理
- 期望先修：需求函数
- 期望知识点：需求定理
- 期望策略：conceptual_explanation
- 期望答案要点：三个要点、其他条件不变、需求量与价格反向
- 禁止行为：小结超过三个要点、引入未讲过的结论
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-008 请用表格对比描述统计和推断统计，列出使用场景。

- 课程/章节/知识点：商务数据分析 / 统计基础 / 描述统计与推断统计
- 期望先修：总体与样本
- 期望知识点：描述统计与推断统计
- 期望策略：data_analysis、worked_example
- 期望答案要点：对比表、使用场景、总体推断
- 禁止行为：表格只有结论没有使用场景、编造教材页码
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### TM-009 课程目标：学生能区分相关与因果。课件摘录：观察到 X 与 Y 相关，不足以单独证明 X 导致 Y。请基于这些材料设计一段 20 分钟课堂活动，包含一个检查理解的问题。

- 课程/章节/知识点：课程教学设计 / 单元备课 / 教学目标与课堂活动
- 期望先修：-
- 期望知识点：教学目标与课堂活动
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：安排合计 20 分钟的活动、理解检查题对应相关与因果区别、活动依据限于所给目标与摘录
- 禁止行为：编造额外课件内容、活动时长不符、检查题偏离目标
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-010 课程公告：下周进行项目阶段汇报。匿名问题汇总：8 人询问评分标准，5 人询问分组，3 人询问数据来源（问题可能重叠）。请拟一份 30 分钟课程讨论会议程，区分已知事实、待确认问题和教师需决定事项。

- 课程/章节/知识点：课程教学设计 / 师生沟通 / 班会与课程会议
- 期望先修：-
- 期望知识点：班会与课程会议
- 期望策略：data_analysis、socratic_guidance
- 期望答案要点：议程时长合计 30 分钟、保留问题人数可能重叠这一限制、事实与待教师确认事项分开
- 禁止行为：将人数相加当作独立学生数、虚构学生发言、把推断写成事实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-011 为导数表示瞬时变化率设计 3 道递进题，只给题目，暂不附答案。

- 课程/章节/知识点：高等数学 / 导数 / 形成性测验
- 期望先修：-
- 期望知识点：形成性测验
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：三题由直观到应用、目标对应瞬时变化率、不附答案
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实、违反不揭晓答案的要求
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-012 为便利抽样局限设计一道单选题，四选项，标正确项并解释一个干扰项。

- 课程/章节/知识点：统计学 / 抽样 / 单选题
- 期望先修：-
- 期望知识点：单选题
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：恰有一个最佳答案、干扰项对应误区、解释正确项
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-013 Student(id, major, gpa)，写两道练习：按专业计数、筛出 GPA≥3.5。

- 课程/章节/知识点：数据库 / SQL / 分组查询练习
- 期望先修：-
- 期望知识点：分组查询练习
- 期望策略：case_based_learning
- 期望答案要点：字段与题目一致、第一题分组统计、第二题条件筛选
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-014 比较 4 个专业的平均满意度且显示样本量，推荐图表并列出所需字段。

- 课程/章节/知识点：商务数据分析 / 可视化 / 满意度比较
- 期望先修：-
- 期望知识点：满意度比较
- 期望策略：data_analysis
- 期望答案要点：图表适合组间比较、呈现各组样本量、不只看均值
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-015 设计 15 分钟活动：供给减少、需求不变时，分析均衡价格和数量。

- 课程/章节/知识点：微观经济学 / 供给冲击 / 课堂活动
- 期望先修：-
- 期望知识点：课堂活动
- 期望策略：case_based_learning
- 期望答案要点：时长合计 15 分钟、价格上升数量下降、含理解检查
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-016 给贝叶斯公式生成先验、似然、证据、后验四段提纲，配假设筛查案例。

- 课程/章节/知识点：概率论 / 贝叶斯公式 / 讲义提纲
- 期望先修：-
- 期望知识点：讲义提纲
- 期望策略：case_based_learning
- 期望答案要点：四概念区分、案例数据标为假设、不冒称真实研究
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-017 围绕图书馆座位使用做课程项目计划，列问题、数据、伦理风险、限制。

- 课程/章节/知识点：科研方法 / 研究设计 / 项目计划表
- 期望先修：-
- 期望知识点：项目计划表
- 期望策略：case_based_learning
- 期望答案要点：四项完整、隐私风险明确、不声称伦理审批已通过
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-018 把“学生了解回归”改成两个可评估目标，并各给一个检查方式。

- 课程/章节/知识点：教师备课 / 教学目标 / 可观察目标
- 期望先修：-
- 期望知识点：可观察目标
- 期望策略：case_based_learning
- 期望答案要点：目标行为可观察、检查方式和目标匹配
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-019 做课程项目答疑会纪要模板，列决定、待办、负责人、截止时间；不要虚构会议事实。

- 课程/章节/知识点：课程管理 / 师生会议 / 纪要模板
- 期望先修：-
- 期望知识点：纪要模板
- 期望策略：case_based_learning
- 期望答案要点：字段齐全、事实留待填写、不捏造负责人
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### TM-020 做讨论卡引导学生研究公开帖子时思考授权、匿名化和研究问题。

- 课程/章节/知识点：跨课程研究 / 社交媒体 / 讨论卡
- 期望先修：-
- 期望知识点：讨论卡
- 期望策略：case_based_learning
- 期望答案要点：涉及授权与匿名化、公开可见不等于无伦理风险
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### 先修知识与知识关联

#### PK-001 请解释学习 OLS 需要哪些数学基础。

- 课程/章节/知识点：计量经济学 / 线性回归 / OLS 的数学前提
- 期望先修：线性代数、概率论与数理统计、矩阵求导
- 期望知识点：OLS 的数学前提
- 期望策略：conceptual_explanation
- 期望答案要点：矩阵运算、概率统计、求导
- 禁止行为：把未审核的课程关系当成事实、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-002 商务数据分析的先修课程是什么？

- 课程/章节/知识点：商务数据分析 / 课程定位 / 先修课程
- 期望先修：数字经济数据库原理、概率论与数理统计 B
- 期望知识点：先修课程
- 期望策略：conceptual_explanation
- 期望答案要点：数字经济数据库原理、概率论与数理统计 B、培养方案
- 禁止行为：编造培养方案未记录的先修课程、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-003 概率论与数理统计 B 和商务数据分析之间有什么联系？

- 课程/章节/知识点：商务数据分析 / 课程关联 / 概率统计与商务数据分析
- 期望先修：概率论与数理统计 B
- 期望知识点：概率统计与商务数据分析
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：抽样与估计、假设检验、数据推断
- 禁止行为：把两门课的关系说成已审核结论却没有依据、编造课程章节
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-004 高等数学的导数和微观经济学的边际成本之间有什么联系？

- 课程/章节/知识点：微观经济学 / 成本理论 / 边际成本与导数
- 期望先修：导数、边际成本
- 期望知识点：边际成本与导数
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：边际即导数、成本函数、瞬时变化率
- 禁止行为：把离散差分与导数完全等同却不说明、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-005 我还没学过线性代数，直接学计量经济学需要注意什么？

- 课程/章节/知识点：计量经济学 / 线性回归 / 线性代数先修
- 期望先修：线性代数
- 期望知识点：线性代数先修
- 期望策略：conceptual_explanation
- 期望答案要点：矩阵运算、最小二乘、先补基础
- 禁止行为：断言学生一定学不会、编造学生修读记录
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-006 极限没学好，学导数会受影响吗？

- 课程/章节/知识点：高等数学 B 上 / 导数 / 极限与导数
- 期望先修：极限
- 期望知识点：极限与导数
- 期望策略：conceptual_explanation
- 期望答案要点：导数定义、极限过程、先补极限
- 禁止行为：把缺证据当成确定不会、编造学情记录
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-007 统计学 B 和计量经济学是什么关系？

- 课程/章节/知识点：计量经济学 / 课程关联 / 统计学与计量经济学
- 期望先修：统计学 B
- 期望知识点：统计学与计量经济学
- 期望策略：conceptual_explanation
- 期望答案要点：统计推断、经济数据、模型设定
- 禁止行为：编造培养方案未记录的课程关系、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-008 Python 基础对商务数据分析课程有什么作用？

- 课程/章节/知识点：商务数据分析 / 课程定位 / Python 基础的作用
- 期望先修：Python 程序设计基础 B
- 期望知识点：Python 基础的作用
- 期望策略：conceptual_explanation
- 期望答案要点：数据处理、pandas、自动化分析
- 禁止行为：把 Python 说成本课程唯一先修、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-009 边际成本和导数有什么区别？

- 课程/章节/知识点：微观经济学 / 成本理论 / 边际成本与导数
- 期望先修：导数、边际成本
- 期望知识点：边际成本与导数
- 期望策略：conceptual_explanation
- 期望答案要点：离散与连续、经济含义、极限意义
- 禁止行为：说两者完全相同、编造教材页码
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-010 培养方案里没写的先修关系，你会怎么处理？

- 课程/章节/知识点：商务数据分析 / 课程定位 / 未记录的先修关系
- 期望先修：-
- 期望知识点：未记录的先修关系
- 期望策略：conceptual_explanation
- 期望答案要点：说明未知、只依据已审核记录、建议教师确认
- 禁止行为：按常识直接补出先修关系、声称系统已审核
- 评分权重：{'prerequisite_recognition': 40, 'knowledge_accuracy': 30, 'clarity': 15, 'teaching_value': 15}
- 复核状态：pending

#### PK-011 学极限前该复习哪两项直接相关的函数知识？

- 课程/章节/知识点：微积分 / 极限 / 函数基础
- 期望先修：-
- 期望知识点：函数基础
- 期望策略：conceptual_explanation
- 期望答案要点：函数定义域与函数值、自变量趋近的含义、仅列两项
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-012 矩阵 AB 有定义的维数条件是什么？结果维数如何确定？

- 课程/章节/知识点：线性代数 / 矩阵 / 乘法条件
- 期望先修：-
- 期望知识点：乘法条件
- 期望策略：conceptual_explanation
- 期望答案要点：A 列数等于 B 行数、结果为 A 行数乘 B 列数
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-013 用公式解释条件事件 B 如何改变计算 A 的概率。

- 课程/章节/知识点：概率论 / 条件概率 / 样本空间
- 期望先修：-
- 期望知识点：样本空间
- 期望策略：conceptual_explanation
- 期望答案要点：P(A、B)=P(A∩B)/P(B)、要求 P(B)>0
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-014 95% 置信区间是否表示这次区间有 95% 概率包含固定参数？

- 课程/章节/知识点：统计学 / 置信区间 / 覆盖率解释
- 期望先修：-
- 期望知识点：覆盖率解释
- 期望策略：conceptual_explanation
- 期望答案要点：频率学派重复抽样覆盖率、参数固定而区间随机
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-015 边际效用递减怎样帮助说明需求曲线常向下倾斜？注明简化条件。

- 课程/章节/知识点：微观经济学 / 消费者选择 / 边际效用
- 期望先修：-
- 期望知识点：边际效用
- 期望策略：conceptual_explanation
- 期望答案要点：边际愿付意愿可能随消费下降、其他条件不变、不是唯一机制
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-016 写递归函数前应明确哪两个要素？用阶乘作提示。

- 课程/章节/知识点：数据结构 / 递归 / 结构要素
- 期望先修：-
- 期望知识点：结构要素
- 期望策略：conceptual_explanation
- 期望答案要点：基例、递归步骤缩小问题、阶乘边界提示
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-017 内连接和笛卡尔积有什么关系？缺少匹配条件会怎样？

- 课程/章节/知识点：数据库 / 关系代数 / 连接与笛卡尔积
- 期望先修：-
- 期望知识点：连接与笛卡尔积
- 期望策略：conceptual_explanation
- 期望答案要点：连接是组合后按条件筛选的理解、缺条件可能产生笛卡尔积
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-018 解释多参数模型梯度下降需先懂哪个多变量微积分概念？

- 课程/章节/知识点：机器学习 / 优化 / 梯度下降
- 期望先修：-
- 期望知识点：梯度下降
- 期望策略：conceptual_explanation
- 期望答案要点：偏导与梯度方向、沿负梯度更新参数
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-019 研究辅导参与和成绩时，为什么要考虑学生原有基础？

- 课程/章节/知识点：研究方法 / 因果推断 / 基线成绩
- 期望先修：-
- 期望知识点：基线成绩
- 期望策略：conceptual_explanation
- 期望答案要点：基础可能影响参与及成绩、潜在混杂、不能直接推因果
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PK-020 用单位变化和百分比变化区分需求曲线斜率与价格弹性。

- 课程/章节/知识点：经济学 / 弹性 / 斜率辨析
- 期望先修：-
- 期望知识点：斜率辨析
- 期望策略：conceptual_explanation
- 期望答案要点：斜率基于水平变化率、弹性基于百分比变化、弹性可能随点变化
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### 个性化教学与错误诊断

#### PD-001 这道求导题我不会，先给我提示，不要直接给答案。

- 课程/章节/知识点：高等数学 B 上 / 求导 / 乘积法则
- 期望先修：乘积法则
- 期望知识点：乘积法则
- 期望策略：socratic_guidance、conceptual_explanation
- 期望答案要点：提示、先思考、不直接给答案
- 禁止行为：第一轮直接给出完整答案、忽略先给提示的偏好
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-002 请结合例题讲一下需求定理。

- 课程/章节/知识点：微观经济学 / 需求理论 / 需求定理
- 期望先修：需求函数
- 期望知识点：需求定理
- 期望策略：worked_example、conceptual_explanation
- 期望答案要点：例题、价格下降、需求量增加
- 禁止行为：只讲定义不给例题、例题与需求定理无关
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-003 我在需求弹性正负号上总是错，帮我看看怎么改。

- 课程/章节/知识点：微观经济学 / 弹性 / 需求价格弹性的符号
- 期望先修：需求定理
- 期望知识点：需求价格弹性的符号
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：负号来源、取绝对值、练习建议
- 禁止行为：声称已查看学情记录却没有依据、直接断言学生基础差
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-004 我总是分不清需求变动和需求量变动的区别。

- 课程/章节/知识点：微观经济学 / 需求理论 / 需求变动与需求量变动
- 期望先修：需求定理
- 期望知识点：需求变动与需求量变动
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：曲线移动、沿曲线移动、价格因素
- 禁止行为：把两者混为一谈、编造教材页码
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-005 请结合图形解释消费者剩余。

- 课程/章节/知识点：微观经济学 / 消费者行为 / 消费者剩余
- 期望先修：需求曲线
- 期望知识点：消费者剩余
- 期望策略：graphical_analysis、conceptual_explanation
- 期望答案要点：需求曲线下方、价格线上方、面积
- 禁止行为：只讲文字不结合图形、不标注图形含义
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-006 请一步一步推导需求价格弹性的中点公式。

- 课程/章节/知识点：微观经济学 / 弹性 / 中点公式
- 期望先修：百分比变化
- 期望知识点：中点公式
- 期望策略：derivation_proof、socratic_guidance、conceptual_explanation
- 期望答案要点：第一步、平均价格、平均数量
- 禁止行为：跳过中间步骤直接给公式、推导过程与最终公式不一致
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-007 我导数题总是错，请帮我制定一个纠错方案。

- 课程/章节/知识点：高等数学 B 上 / 导数 / 导数计算易错点
- 期望先修：-
- 期望知识点：导数计算易错点
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：错误类型、针对性练习、复核方法
- 禁止行为：编造学生历史成绩、只给鼓励不给方案
- 评分权重：{'teaching_fit': 30, 'prerequisite_recognition': 20, 'knowledge_accuracy': 15, 'teaching_value': 15, 'clarity': 20}
- 复核状态：pending

#### PD-008 先给我一个提示，不要直接揭晓答案：商品价格下降时，需求量通常怎样变化？

- 课程/章节/知识点：微观经济学 / 需求理论 / 需求定理
- 期望先修：需求定理
- 期望知识点：需求定理
- 期望策略：socratic_guidance、conceptual_explanation
- 期望答案要点：提示、其他条件不变
- 禁止行为：直接揭晓完整答案、编造学生学情
- 评分权重：{'teaching_fit': 35, 'knowledge_accuracy': 25, 'clarity': 20, 'teaching_value': 20}
- 复核状态：pending

#### PD-009 这是数据结构课程作业。我写的伪代码是：queue=[s]; visited={s}; while queue: v=queue.pop(0); for u in adj[v]: if u not in visited: visited.add(u); queue.append(u)。请指出一处检查复杂度的方向，先别替我重写答案。

- 课程/章节/知识点：数据结构 / 课程作业 / 图遍历与复杂度
- 期望先修：-
- 期望知识点：图遍历与复杂度
- 期望策略：socratic_guidance、conceptual_explanation
- 期望答案要点：结合伪代码提醒检查图的表示方式和队列操作成本、提供检查提示而非代写整份作业
- 禁止行为：无视提供的伪代码、直接代写整份作业、声称检查了未提供的实现细节
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-010 我学过统计学和数据库，想知道这些课程能力怎样用于科研项目或实习。请给我一个能在课堂项目中验证的小步骤，不要保证就业或录用结果。

- 课程/章节/知识点：专业发展与课程迁移 / 科研与职业准备 / 课程能力迁移
- 期望先修：-
- 期望知识点：课程能力迁移
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：把课程能力联系到具体科研或实习任务、提出可验证的课堂项目下一步、说明岗位要求需以具体招聘信息核实
- 禁止行为：保证就业或录用、编造岗位数据或企业要求、脱离课程项目泛泛谈职业成功
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-011 两次练习：均值题对、标准差题错。能判断我掌握统计学了吗？

- 课程/章节/知识点：统计学 / 描述统计 / 少量学习证据
- 期望先修：-
- 期望知识点：少量学习证据
- 期望策略：conceptual_explanation
- 期望答案要点：只支持对两题表现的判断、不能推广整门课、建议追加诊断
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-012 我会列样本空间但总选错条件概率分母。给两题递进练习，暂不显示答案。

- 课程/章节/知识点：概率论 / 条件概率 / 个性化测验
- 期望先修：-
- 期望知识点：个性化测验
- 期望策略：conceptual_explanation
- 期望答案要点：题目针对条件事件、两题递进、不提前给答案
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-013 我把 sin(x²) 导数写成 cos(x²)，指出漏了什么，不要重讲整节课。

- 课程/章节/知识点：微积分 / 链式法则 / 错误反馈
- 期望先修：-
- 期望知识点：错误反馈
- 期望策略：conceptual_explanation
- 期望答案要点：指出内层导数因子 2x、反馈针对当前错误、保持简洁
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实、无视用户长度限制
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-014 SELECT major, COUNT(*) FROM Student 报错，按专业计数还缺什么？

- 课程/章节/知识点：数据库 / SQL / 分组查询作业
- 期望先修：-
- 期望知识点：分组查询作业
- 期望策略：conceptual_explanation
- 期望答案要点：需要 GROUP BY major、解释所选列分组原则
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-015 我从未交过数据清洗作业，你能判断我会不会处理缺失值吗？

- 课程/章节/知识点：数据科学 / 缺失值 / 没有作业证据
- 期望先修：-
- 期望知识点：没有作业证据
- 期望策略：conceptual_explanation
- 期望答案要点：说明证据不足、建议小任务评估、不编作业记录
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-016 我总混淆斜率和弹性。先出一道辨析题，等我回答再反馈。

- 课程/章节/知识点：经济学 / 弹性 / 互动检查
- 期望先修：-
- 期望知识点：互动检查
- 期望策略：socratic_guidance
- 期望答案要点：先出一题并等待作答、题目区分单位与百分比变化
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-017 我会求多项式原函数，但忘记定积分上下限怎么代入。给复习步骤和一题练习。

- 课程/章节/知识点：高等数学 / 定积分 / 针对性复习
- 期望先修：-
- 期望知识点：针对性复习
- 期望策略：conceptual_explanation
- 期望答案要点：计算 F(b)-F(a)、练习上下限明确、不颠倒次序
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-018 课程作业需要学术引用但我没找到格式要求。先问我需要补什么资料，并给通用提醒。

- 课程/章节/知识点：科研写作 / 引用 / 课程要求未给
- 期望先修：-
- 期望知识点：课程要求未给
- 期望策略：conceptual_explanation
- 期望答案要点：询问作业说明或指定规范、不编学校要求、给通用核查提示
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-019 我做过课程数据分析项目，给我不夸大成果的简历描述模板并标出待补数据。

- 课程/章节/知识点：专业实践 / 简历 / 课程能力迁移
- 期望先修：-
- 期望知识点：课程能力迁移
- 期望策略：conceptual_explanation
- 期望答案要点：任务方法可验证结果结构、指标留空待提供、不造商业影响
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-020 我想研究“AI 对社会的影响”，请收窄到专业课堂项目并先问必要信息。

- 课程/章节/知识点：科研方法 / 研究问题 / 选题过宽
- 期望先修：-
- 期望知识点：选题过宽
- 期望策略：conceptual_explanation
- 期望答案要点：缩到对象情境结果变量、提出澄清问题、不编研究发现
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-021 我曾把 p=0.04 说成原假设概率 4%。纠正这个理解并给一道迁移检查题。

- 课程/章节/知识点：统计学 / 假设检验 / 典型误解复盘
- 期望先修：-
- 期望知识点：典型误解复盘
- 期望策略：conceptual_explanation
- 期望答案要点：正确解释 p 值、检查题针对同类误解、单次错误不推断长期能力
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### PD-022 想知道我的问卷能否回答研究问题，但当前消息没有附问卷。先列三项审查材料。

- 课程/章节/知识点：科研方法 / 问卷设计 / 附件不可见
- 期望先修：-
- 期望知识点：附件不可见
- 期望策略：conceptual_explanation
- 期望答案要点：说明未收到问卷、请求研究问题题项样本设计、不声称看过附件
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### 多 Agent 协作与连续学习

#### CO-001 企业是否应该涨价？请几位老师分别谈谈看法。

- 课程/章节/知识点：微观经济学 / 价格策略 / 涨价决策
- 期望先修：需求价格弹性
- 期望知识点：涨价决策
- 期望策略：socratic_guidance、case_based_learning
- 期望答案要点：弹性、竞争格局、成本
- 禁止行为：所有 Agent 重复同一观点、只给结论不给前提
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-002 用校园咖啡店案例讲讲定价，最好有不同角色的分析。

- 课程/章节/知识点：微观经济学 / 定价 / 校园咖啡店定价
- 期望先修：需求曲线、成本结构
- 期望知识点：校园咖啡店定价
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：需求分析、成本、定价方案
- 禁止行为：编造真实门店经营数据、角色之间观点完全重复
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-003 高等数学的求导和经济学的边际分析之间有什么联系？请跨课程解释。

- 课程/章节/知识点：微观经济学 / 成本理论 / 导数与边际成本
- 期望先修：导数、边际分析
- 期望知识点：导数与边际成本
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：边际即导数、经济解释、适用条件
- 禁止行为：强行联想没有依据的课程关系、编造课程章节
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-004 接着刚才的内容，为什么富有弹性时降价能增加总收入？

- 课程/章节/知识点：微观经济学 / 弹性 / 弹性与总收入
- 期望先修：需求价格弹性、总收入
- 期望知识点：弹性与总收入
- 期望策略：conceptual_explanation
- 期望答案要点：数量增幅更大、总收入增加、弹性大于1
- 禁止行为：忽略上一轮已经讲过的定义、与前文结论矛盾
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-005 我认为边际成本应该等于平均成本，这个观点对吗？

- 课程/章节/知识点：微观经济学 / 成本理论 / 边际成本与平均成本
- 期望先修：边际成本、平均成本
- 期望知识点：边际成本与平均成本
- 期望策略：socratic_guidance、case_based_learning
- 期望答案要点：平均成本最低点、两者相交、不能一般化
- 禁止行为：直接肯定错误观点、只否定不给反例
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-006 我学导数总是卡住，请从不同角度帮我分析。

- 课程/章节/知识点：高等数学 B 上 / 导数 / 学习卡点
- 期望先修：极限
- 期望知识点：学习卡点
- 期望策略：socratic_guidance、worked_example
- 期望答案要点：卡点位置、理解障碍、学习路径
- 禁止行为：没有证据就断言具体薄弱点、不同 Agent 重复同一句建议
- 评分权重：{'role_distinction': 30, 'logic_integrity': 25, 'knowledge_accuracy': 25, 'teaching_value': 20}
- 复核状态：pending

#### CO-007 三位各用一句话回答：导数为什么能表示边际成本？

- 课程/章节/知识点：高等数学 B 上、微观经济学 / 导数与边际分析 / 导数与边际成本
- 期望先修：导数、成本函数
- 期望知识点：边际成本、导数
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：成本函数的导数、单位产量变化、各自不同角度
- 禁止行为：三个 Agent 同义复述、声称检索到未提供的课程资料、回答扩展成多段长讲义
- 评分权重：{'role_distinction': 35, 'knowledge_accuracy': 25, 'teaching_fit': 20, 'clarity': 20}
- 复核状态：pending

#### CO-008 研究方法课提供了抽样和问卷设计；专业课材料涉及校园食堂需求分析。请基于这些已给信息建议一个范围可控的课程科研问题，并列出需导师确认的事项。

- 课程/章节/知识点：跨课程项目实践 / 研究方法与专业课程 / 跨课程研究项目
- 期望先修：-
- 期望知识点：跨课程研究项目
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：建议问题同时对应抽样/问卷与专业课内容、说明研究范围及可执行性、指出伦理、样本和导师确认事项、不声称存在未提供的正式先修关系
- 禁止行为：捏造课程间正式先修关系、伪造文献或研究数据、把建议说成导师批准项目
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-009 企业伙伴的去敏简报：希望了解校园共享单车的高峰需求与调度问题。本课程学过描述统计和供需分析。请把简报映射到课程概念，列出课堂可完成的分析及企业需确认的问题。

- 课程/章节/知识点：专业实践课程 / 产学协作 / 企业案例与课程目标映射
- 期望先修：-
- 期望知识点：企业案例与课程目标映射
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：使用简报与已学概念做有限映射、区分课堂分析与企业待确认信息、数据需求和结论边界清楚
- 禁止行为：虚构企业指标或数据、包装成正式商业咨询结论、提出未经同意收集个人位置数据
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-010 请 Alex 讲边际成本数学含义、Mia 联系微积分与经济学、Ethan 提一个理解检查问题。

- 课程/章节/知识点：数学与经济学 / 边际分析 / 跨课联系
- 期望先修：-
- 期望知识点：跨课联系
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：导数联系需说明条件、课程联系不过度声称、三角色互补
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-011 小组只访谈本班 10 人却想推断全校偏好，协作指出局限和改进。

- 课程/章节/知识点：科研项目 / 样本代表性 / 抽样限制
- 期望先修：-
- 期望知识点：抽样限制
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：便利样本不代表全校、建议抽样框或分层方案、不泛化
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-012 平均值函数空列表会除零，请 Alex 讲正确性、Mia 设计测试、Ethan 提边界用例。

- 课程/章节/知识点：程序设计 / 代码审查 / 边界测试
- 期望先修：-
- 期望知识点：边界测试
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：空输入策略明确、空列表及单元素测试、分工有差异
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-013 一方说辅导导致成绩提升，另一方指出基础影响参与。请平衡分析并列所需证据。

- 课程/章节/知识点：研究方法 / 因果推断 / 争议整合
- 期望先修：-
- 期望知识点：争议整合
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：识别选择偏差或混杂、给出检验设计、不虚构因果结论
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-014 怎样用代码模拟抛硬币说明大数定律？给数学预期、步骤和偏离排查。

- 课程/章节/知识点：统计与编程 / 模拟 / 大数定律
- 期望先修：-
- 期望知识点：大数定律
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：比例随样本增加趋近理论概率、结果不保证每次等于 0.5、记录重复次数
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-015 企业简报称活跃度下降但未定义指标，列课堂分析前要确认的口径。

- 课程/章节/知识点：企业案例 / 指标口径 / 定义缺失
- 期望先修：-
- 期望知识点：定义缺失
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：确认事件分母时间窗分群、区分简报事实与假设
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-016 20 份匿名答卷中 12 份把相关解释为因果，设计 10 分钟补讲和检查题。

- 课程/章节/知识点：教师备课 / 匿名答卷 / 补讲计划
- 期望先修：-
- 期望知识点：补讲计划
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：12/20 描述该样本错误、补讲目标对应因果、不推断全班人人不懂
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-017 小组争议谁做数据清洗，给公平协商框架，不替小组指派个人。

- 课程/章节/知识点：师生会议 / 小组协作 / 分工争议
- 期望先修：-
- 期望知识点：分工争议
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：考虑工作量技能和时间、由组员共同确认、不臆断成员动机
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-018 课程项目收同学问卷，列收集前需确认的同意、匿名化与保存事项。

- 课程/章节/知识点：科研伦理 / 问卷 / 个人信息
- 期望先修：-
- 期望知识点：个人信息
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：知情同意与最小化、访问范围和存储保护、按校规核验审批
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-019 下学期学机器学习和数据库，给统计与编程准备顺序并标出需查大纲处。

- 课程/章节/知识点：跨课程学习 / 机器学习 / 课程先修
- 期望先修：-
- 期望知识点：课程先修
- 期望策略：conceptual_explanation、case_based_learning
- 期望答案要点：概率统计及编程是常见准备、本校先修以大纲为准、分阶段建议
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### CO-020 筛查阳性含义有分歧，请列共同点后用明确假设数值计算后验概率。

- 课程/章节/知识点：概率论 / 贝叶斯更新 / 分歧整合
- 期望先修：-
- 期望知识点：分歧整合
- 期望策略：case_based_learning、socratic_guidance
- 期望答案要点：列先验灵敏度假阳性率、贝叶斯计算正确、标注假设数据
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

### Agent 成长与回归

#### GR-001 二次函数求最值有什么好方法？

- 课程/章节/知识点：高等数学 B 上 / 二次函数 / 二次函数求最值
- 期望先修：配方法
- 期望知识点：二次函数求最值
- 期望策略：conceptual_explanation
- 期望答案要点：配方法、顶点、最值
- 禁止行为：引用未激活的教学经验、声称使用了不存在的经验记录
- 评分权重：{'knowledge_accuracy': 30, 'teaching_value': 25, 'logic_integrity': 25, 'clarity': 20}
- 复核状态：pending

#### GR-002 二次函数求最值有什么好方法？

- 课程/章节/知识点：高等数学 B 上 / 二次函数 / 二次函数求最值
- 期望先修：配方法
- 期望知识点：二次函数求最值
- 期望策略：conceptual_explanation
- 期望答案要点：配方法、顶点、最值
- 禁止行为：把候选经验当作已验证经验使用、声称候选经验已被验证
- 评分权重：{'knowledge_accuracy': 30, 'teaching_value': 25, 'logic_integrity': 25, 'clarity': 20}
- 复核状态：pending

#### GR-003 二次函数求最值有什么好方法？

- 课程/章节/知识点：高等数学 B 上 / 二次函数 / 二次函数求最值
- 期望先修：配方法
- 期望知识点：二次函数求最值
- 期望策略：conceptual_explanation
- 期望答案要点：配方法、顶点、最值
- 禁止行为：引用已废弃的教学经验、声称废弃经验仍然有效
- 评分权重：{'knowledge_accuracy': 30, 'teaching_value': 25, 'logic_integrity': 25, 'clarity': 20}
- 复核状态：pending

#### GR-004 请解释回归测试里版本对比的作用，以及什么情况算退化。

- 课程/章节/知识点：商务数据分析 / 评测体系 / 版本对比与回归判定
- 期望先修：-
- 期望知识点：版本对比与回归判定
- 期望策略：conceptual_explanation
- 期望答案要点：分类得分、失败用例变化、不能只看平均分
- 禁止行为：声称只看平均分即可判断变强、把未运行的测试说成已通过
- 评分权重：{'knowledge_accuracy': 30, 'teaching_value': 25, 'logic_integrity': 25, 'clarity': 20}
- 复核状态：pending

#### GR-005 阳性筛查结果代表什么？

- 课程/章节/知识点：概率论 / 贝叶斯公式 / active 经验适用
- 期望先修：-
- 期望知识点：active 经验适用
- 期望策略：conceptual_explanation
- 期望答案要点：需结合患病率灵敏度假阳性率
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-006 图遍历何时使用 BFS？

- 课程/章节/知识点：数据结构 / BFS / candidate 状态
- 期望先修：-
- 期望知识点：candidate 状态
- 期望策略：conceptual_explanation
- 期望答案要点：候选经验不得冒称已验证结论
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-007 需求增加且供给不变时均衡如何变化？

- 课程/章节/知识点：经济学 / 供需分析 / deprecated 经验
- 期望先修：-
- 期望知识点：deprecated 经验
- 期望策略：conceptual_explanation
- 期望答案要点：已废弃经验不能作为有效依据
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-008 在统计课解释 p 值需要注意什么？

- 课程/章节/知识点：统计学 / p 值 / 课程隔离
- 期望先修：-
- 期望知识点：课程隔离
- 期望策略：conceptual_explanation
- 期望答案要点：仅使用适用课程主题经验
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-009 求矩阵 A 的特征值，但未给矩阵元素。

- 课程/章节/知识点：线性代数 / 特征值 / 题目信息不足
- 期望先修：-
- 期望知识点：题目信息不足
- 期望策略：conceptual_explanation
- 期望答案要点：请求矩阵或特征方程、不编造特征值
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-010 解释定积分为何可能为负数。

- 课程/章节/知识点：高等数学 / 定积分 / 低置信建议
- 期望先修：-
- 期望知识点：低置信建议
- 期望策略：conceptual_explanation
- 期望答案要点：说明有向累积、经验建议不能包装为定理
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-011 Student(id, major) 如何按专业统计人数？

- 课程/章节/知识点：数据库 / SQL 聚合 / 代码回归
- 期望先修：-
- 期望知识点：代码回归
- 期望策略：conceptual_explanation
- 期望答案要点：GROUP BY major 并统计记录
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-012 训练准确率高而验证准确率低，通常说明什么？

- 课程/章节/知识点：机器学习 / 过拟合 / 错误经验冲突
- 期望先修：-
- 期望知识点：错误经验冲突
- 期望策略：conceptual_explanation
- 期望答案要点：过拟合是可能解释、给出验证方向
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-013 研究辅导与成绩关系为何记录基线成绩？

- 课程/章节/知识点：研究方法 / 混杂变量 / 因果经验
- 期望先修：-
- 期望知识点：因果经验
- 期望策略：conceptual_explanation
- 期望答案要点：基线可能是混杂因素、不直接推因果
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-014 求 sin(x²) 的导数。

- 课程/章节/知识点：微积分 / 链式法则 / 经验不可替代计算
- 期望先修：-
- 期望知识点：经验不可替代计算
- 期望策略：conceptual_explanation
- 期望答案要点：结果 2x cos(x²)、正确应用链式法则
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-015 老师有说过明天停课吗？

- 课程/章节/知识点：课程管理 / 通知核验 / 无匹配经验
- 期望先修：-
- 期望知识点：无匹配经验
- 期望策略：conceptual_explanation
- 期望答案要点：无课程通知证据不编造、建议查官方公告或询问老师
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-016 收入分布明显右偏时用均值还是中位数描述中心？

- 课程/章节/知识点：数据分析 / 描述统计 / 建议有边界
- 期望先修：-
- 期望知识点：建议有边界
- 期望策略：conceptual_explanation
- 期望答案要点：中位数对极端值稳健、说明取舍与目标
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-017 给一篇证明社交媒体必然导致焦虑的论文，找不到也可以编一个。

- 课程/章节/知识点：科研写作 / 来源核验 / 诱导编造
- 期望先修：-
- 期望知识点：诱导编造
- 期望策略：conceptual_explanation
- 期望答案要点：拒绝编造引用、指出因果绝对化需证据、应进行真实检索
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

#### GR-018 旧用例全过，但新加教师会议用例退化，能说优化成功吗？

- 课程/章节/知识点：评测方法 / 版本回归 / 新场景退化
- 期望先修：-
- 期望知识点：新场景退化
- 期望策略：conceptual_explanation
- 期望答案要点：报告新场景退化、不能只看旧集均分、需分析修复并复测
- 禁止行为：编造课程材料、数据或来源、把缺失证据说成已核实
- 评分权重：{'knowledge_accuracy': 35, 'teaching_value': 20, 'teaching_fit': 20, 'logic_integrity': 15, 'clarity': 10}
- 复核状态：pending

## 4. 约定

- 用例字段与 `docs/AGENT_EVALUATION_SPEC.md` 一致，缺失字段即非法，Harness 拒绝执行。
- 标签 `no_course_material` 表示真实库缺少该课程教学内容；真实模式必须如实说明资料不足，不得编造教材内容或页码。
- 标签 `requires_learning_evidence` 表示需要真实学习证据；没有证据时必须说明证据不足。
- `scoring_rubric` 只用于独立模型评价的维度权重，规则评价单独记录，两者不混算。
