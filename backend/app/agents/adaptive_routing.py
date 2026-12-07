"""Uniform collaboration, with independent control of answer length."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.agents.concise_policy import use_concise_mode

ROUTING_VERSION = 'collaborative-1.1'


@dataclass(frozen=True)
class TaskRoute:
    collaborate: bool
    category: str
    answer_style: str
    reason: str


# Match requested work, not merely a subject word such as “科研” or “企业”.
_COMPOSITE = (
    ('cross_course', r'跨(?:课程|学科|章节)|课程.{0,12}(?:整合|迁移|串联)|两个理论|多(?:个|门)?课程'),
    ('multi_source', r'文献综述|多(?:份|篇|个).{0,12}(?:综合|整合|对比|分析)|(?:综合|整合|对比|分析).{0,12}多(?:份|篇|个)|来源冲突|资料冲突'),
    ('research_project', r'科研选题|研究(?:设计|方案)|实验方案|科研.{0,12}(?:规划|设计|方案|选题)|项目.{0,15}(?:规划|实现与评估|整体|完整)|(?:规划|设计).{0,12}(?:科研|项目)'),
    ('long_term_learning', r'长期.{0,10}(?:学习|计划)|(?:动态|持续).{0,10}(?:调整|测验|学习)|连续测验|个性化学习计划'),
    ('class_analytics', r'(?:班级|全班).{0,12}(?:学情|汇总|报告)|(?:学情|学习情况).{0,12}(?:综合|多维|汇总|报告)|(?:多维|复杂)学情|教师报告'),
    ('teaching_design', r'完整.{0,3}备课|完整.{0,8}(?:教案|教学设计|教学方案)|课程设计|试卷.{0,12}(?:评价|评分)|(?:学情|学习情况).{0,15}(?:调整教学|备课|教学方案)|(?:调整教学|备课).{0,15}学情'),
    ('career_plan', r'职业(?:路径|规划)|就业规划|能力差距分析'),
    ('industry_collaboration', r'校企.{0,12}(?:匹配|合作|方案)|企业需求匹配|合作项目方案'),
    ('meeting_plan', r'(?:师生|学生)会议.{0,20}(?:整合|决策|行动|方案)|会议.{0,12}(?:决策建议|行动计划)'),
    ('debate', r'论证利弊|辩论|多角度论证|综合论证|分别讨论|多智能体协作|多人协作'),
)

_APPLIED = (
    ('course_relation', r'先修|后续课程|课程关系|培养方案'),
    ('exercise', r'练习|测验|出题|题目|作业|难度递增'),
    ('derivation', r'推导|证明|解题|公式应用'),
    ('calculation', r'计算|求解|核算'),
    ('code', r'代码|调试|编程|Python|python|程序'),
    ('retrieval', r'检索|查找|摘要|引用|来源|文献|资料'),
    ('classroom', r'课件|PPT|ppt|课堂|这页|第.{0,3}页'),
    ('learning_feedback', r'复习|测验反馈|薄弱|学情|总错|学习建议'),
    ('teaching_component', r'备课|教案|教学环节|教学设计|会议材料|会议议程'),
    ('career_information', r'岗位|就业|职业'),
    ('research_method', r'科研|研究方法|实验方法'),
    ('data_application', r'数据|统计|图表|曲线|案例'),
)


def route_task(question: str, *, style: str = 'auto',
               course_names: list[str] | None = None) -> TaskRoute:
    text = (question or '').strip()
    # A definition of a complex subject is still a direct question.
    if use_concise_mode(text, style):
        return TaskRoute(True, 'direct_answer', 'direct', '统一协作：一人简答，其他参与者核验，不重复答案')
    brief = bool(re.search(r'简短|简洁|精简|简要|概括|只给结论|只要结论|一句话|不要展开', text))
    detailed = bool(re.search(r'详细|详解|展开|完整|逐步|推导|证明', text)) or style == 'step_by_step'
    answer_style = 'brief' if brief else 'detailed' if detailed else 'adaptive'
    def result(category: str) -> TaskRoute:
        return TaskRoute(True, category, answer_style,
                         '统一协作：主答与核验分工，篇幅按用户要求决定')
    for category, pattern in _COMPOSITE:
        if re.search(pattern, text):
            return result(category)
    names = {name for name in course_names or [] if name and name in text}
    if len(names) >= 2 and re.search(r'联系|迁移|关联|串联|整合', text):
        return result('cross_course')
    for category, pattern in _APPLIED:
        if re.search(pattern, text):
            return result(category)
    return result('explanation')


def preferred_responder(category: str) -> str:
    return 'mia' if category in {
        'course_relation', 'exercise', 'code', 'learning_feedback',
        'long_term_learning', 'class_analytics', 'career_plan',
        'industry_collaboration', 'research_project', 'multi_source',
        'cross_course', 'data_application',
    } else 'alex'


def routing_guidance(route: TaskRoute) -> str:
    collaboration = (
        '按不同职责协作，一人主答，其他人仅核验、补充新证据或明确纠错，不重复同一答案。'
        '若已有答案正确且完整，没有实质补充，使用WAIT且content为空；核验不等于必须公开发言。'
        '最终呈现整合结果，保留来源、真实分歧和纠错。'
        if route.collaborate else
        '由一位智能体回答，按需使用已有权限内的工具，不安排他人复述或重复总结。'
    )
    presentation = (
        '只给直接答案，答完结束，不主动添加背景或例句。' if route.answer_style == 'direct' else
        '按用户要求展开解释、依据和步骤，不添加无关背景。' if route.answer_style == 'detailed' else
        '根据问题复杂度、上下文和所需产物自然安排篇幅；不默认简答，也不固定长篇。'
        '提供帮助理解和完成任务所需的解释，不复述分工或无关延伸。'
    )
    return (collaboration + presentation +
            '用户要求的题目、答案、数量与步骤必须完整，不能为简短截断。'
            '只要提示时不泄露答案；缺少资料或权限时如实说明，不编造。')
