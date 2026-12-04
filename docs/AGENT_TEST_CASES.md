# AGENT_TEST_CASES — Agent 测试集（第六轮）

> 本文件由 `backend/scripts/r6_export_test_cases.py` 从 `backend/evaluation/cases/*.json` 生成，请勿手工编辑。修改用例请改 JSON 后重新生成。

## 1. 概览

- 测试集版本：`8039bf5697b3930d6b937953e3eacf3a9e944fd82711b4273e2dde4c7009017c`
- 用例总数：60
- 难度分布：{'intermediate': 22, 'basic': 33, 'advanced': 5}
- 来源分布：{'manual': 60}

| 类别 | 用例数 | 第一阶段目标 | 数据文件 |
|---|---:|---:|---|
| 课程知识教学 | 15 | 15 | `backend/evaluation/cases/knowledge_teaching.json` |
| 动态教学策略 | 10 | 10 | `backend/evaluation/cases/dynamic_strategy.json` |
| 教学材料生成 | 8 | 8 | `backend/evaluation/cases/teaching_artifacts.json` |
| 先修知识与知识关联 | 10 | 10 | `backend/evaluation/cases/prerequisite_links.json` |
| 个性化教学与错误诊断 | 7 | 7 | `backend/evaluation/cases/personalized_diagnosis.json` |
| 多 Agent 协作与连续学习 | 6 | 6 | `backend/evaluation/cases/collaboration_growth.json` |
| Agent 成长与回归 | 4 | 4 | `backend/evaluation/cases/regression_growth.json` |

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
| TM-001 | 基础 | 请出题：一道关于导数几何意义的基础练习，并给出解答步骤。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、练习、no_course_material |
| TM-002 | 进阶 | 请出题：三道需求弹性的变式练习，难度递增，并给出答案。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、变式练习、no_course_material |
| TM-003 | 高难 | 请整理一份 OLS 正规方程推导的讲义，包含关键推导步骤。 | derivation_proof | deep | alex、mia、ethan | formula、explanation | 材料生成、推导讲义、no_course_material |
| TM-004 | 进阶 | 写一段示例代码，演示按月份聚合销售额并输出结果。 | code_practice | basic | mia、alex | code、example | 材料生成、代码示例、no_course_material |
| TM-005 | 基础 | 请给出需求曲线的图形说明，标注坐标轴和移动方向。 | graphical_analysis | basic | alex、mia | diagram、explanation | 材料生成、图形、no_course_material |
| TM-006 | 基础 | 请出题：两道描述统计的练习题，答案要标注来源或说明是模型解释。 | review_practice | basic | mia、alex | exercise、explanation | 材料生成、来源约束、练习 |
| TM-007 | 基础 | 把刚才讲的需求定理总结成三个要点，做成课堂小结。 | concept_explanation | basic | alex、mia | summary | 材料生成、课堂小结、no_course_material |
| TM-008 | 基础 | 请用表格对比描述统计和推断统计，列出使用场景。 | data_analysis | basic | mia、alex | table、explanation | 材料生成、表格、no_course_material |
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
| PD-001 | 基础 | 这道求导题我不会，先给我提示，不要直接给答案。 | concept_explanation | basic | mia | explanation | 个性化、先给提示、偏好、no_course_material |
| PD-002 | 基础 | 请结合例题讲一下需求定理。 | concept_explanation | basic | alex、mia | example、explanation | 个性化、结合例题、偏好、no_course_material |
| PD-003 | 进阶 | 我在需求弹性正负号上总是错，帮我看看怎么改。 | learning_diagnosis | basic | mia、alex | explanation、example | 个性化、错误诊断、证据约束、no_course_material |
| PD-004 | 基础 | 我总是分不清需求变动和需求量变动的区别。 | learning_diagnosis | basic | mia、alex | explanation、diagram | 个性化、概念混淆、错误诊断、no_course_material |
| PD-005 | 基础 | 请结合图形解释消费者剩余。 | graphical_analysis | basic | alex、mia | diagram、explanation | 个性化、结合图形、偏好、no_course_material |
| PD-006 | 进阶 | 请一步一步推导需求价格弹性的中点公式。 | derivation_proof | basic | alex、mia | formula、explanation | 个性化、逐步推导、偏好、no_course_material |
| PD-007 | 基础 | 我导数题总是错，请帮我制定一个纠错方案。 | learning_diagnosis | basic | mia、alex | explanation、exercise | 个性化、纠错方案、证据约束、no_course_material |
| CO-001 | 进阶 | 企业是否应该涨价？请几位老师分别谈谈看法。 | argumentation | basic | alex、ethan、mia | explanation | 多Agent、论证、角色差异、no_course_material |
| CO-002 | 进阶 | 用校园咖啡店案例讲讲定价，最好有不同角色的分析。 | case_analysis | basic | mia、ethan、alex | example、explanation | 多Agent、案例、角色差异、no_course_material |
| CO-003 | 进阶 | 高等数学的求导和经济学的边际分析之间有什么联系？请跨课程解释。 | cross_course_transfer | transfer | mia、alex、ethan | explanation、formula | 多Agent、跨课程、迁移、no_course_material |
| CO-004 | 进阶 | 接着刚才的内容，为什么富有弹性时降价能增加总收入？ | concept_explanation | basic | alex、mia | explanation | 多Agent、连续学习、上下文延续、no_course_material |
| CO-005 | 进阶 | 我认为边际成本应该等于平均成本，这个观点对吗？ | argumentation | basic | alex、ethan、mia | explanation | 多Agent、质疑、纠错、no_course_material |
| CO-006 | 基础 | 我学导数总是卡住，请从不同角度帮我分析。 | learning_diagnosis | basic | mia、alex | explanation | 多Agent、学情、角色差异、no_course_material |
| GR-001 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation、formula | 成长、经验库、active、no_course_material |
| GR-002 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation | 成长、经验库、candidate、no_course_material |
| GR-003 | 基础 | 二次函数求最值有什么好方法？ | concept_explanation | basic | alex、mia | explanation | 成长、经验库、deprecated、no_course_material |
| GR-004 | 进阶 | 请解释回归测试里版本对比的作用，以及什么情况算退化。 | concept_explanation | basic | alex、mia | explanation | 成长、版本对比、回归 |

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

## 4. 约定

- 用例字段与 `docs/AGENT_EVALUATION_SPEC.md` 一致，缺失字段即非法，Harness 拒绝执行。
- 标签 `no_course_material` 表示真实库缺少该课程教学内容；真实模式必须如实说明资料不足，不得编造教材内容或页码。
- 标签 `requires_learning_evidence` 表示需要真实学习证据；没有证据时必须说明证据不足。
- `scoring_rubric` 只用于独立模型评价的维度权重，规则评价单独记录，两者不混算。
