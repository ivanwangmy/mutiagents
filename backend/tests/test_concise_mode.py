"""Synthetic behavioral checks, with no live model requests."""
import asyncio

import pytest

from app.agents.concise_policy import concise_kind, use_concise_mode
from app.agents.discussion import DiscussionRunner
from app.services.teaching_planner import PlanningInput, plan_teaching
from test_learning_delivery import setup, run_turn, decision


SIMPLE = [
    ('winter是什么意思', '冬天、冬季。'),
    ('apple什么意思？', '苹果。'),
    ('“谢谢”用英语怎么说？', 'Thank you.'),
    ('翻译：Good morning.', '早上好。'),
    ('2+3等于多少？', '5。'),
    ('（12-2）÷5=?', '2。'),
    ('1千米是多少米？', '1000米。'),
    ('2小时等于多少分钟？', '120分钟。'),
    ('CPU的全称是什么？', 'Central Processing Unit，中央处理器。'),
    ('什么是导数？', '导数表示函数在某一点的瞬时变化率。'),
    ('导数的定义是什么？', '导数是函数增量与自变量增量之比的极限。'),
    ('水的化学式是什么？', 'H₂O。'),
    ('Python中文叫什么？', '通常直接叫Python，也称“蟒蛇”。'),
    ('7是质数吗？', '是。'),
    ('“He go to school”对吗？', '应改为“He goes to school.”'),
    ('纠正拼写：recieve', 'receive'),
    ('这段话里的截止日期是哪天？', '目前没有提供原文，无法确定截止日期。'),
    ('提取原文中的姓名', '请提供需要提取姓名的原文。'),
    ('怎么换行？', '按Shift+Enter。'),
    ('如何复制文本？', '选中文本后按Ctrl+C。'),
]


@pytest.mark.parametrize('question,answer', SIMPLE)
def test_simple_categories_route_to_primary_and_reviewer(question, answer):
    assert concise_kind(question)
    assert not use_concise_mode(question)
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    assert len(plan.agents) == 2
    assert plan.agents[0]['agent_id'] in ['alex', 'mia', 'ethan']
    assert plan.synthesis['required']
    assert plan.answer_style == 'adaptive'


@pytest.mark.parametrize('question', ['简短回答：什么是导数？', '简洁回答：2+3=?'])
def test_explicit_brevity_is_opt_in(question):
    assert use_concise_mode(question)
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia']))
    assert plan.collaborate
    assert plan.answer_style == 'direct'


@pytest.mark.parametrize('question', [
    'winter是什么意思？请给出三个例句',
    '什么是导数？请详细解释并举例',
    '为什么7是质数？', '请逐步推导需求函数',
    '只要提示，不要答案：7是质数吗？',
    '请分别讨论课程A与课程B的先修关系',
    '请备课并安排三道难度递增的练习',
    '导数是什么，以及有什么用途？',
    '什么是导数，给我两道题',
])
def test_expansion_and_limits_do_not_get_simple_route(question):
    assert concise_kind(question) is None


@pytest.mark.parametrize('style', ['hint_first', 'with_examples', 'step_by_step', 'with_code'])
def test_explicit_teaching_preference_preserved(style):
    assert not use_concise_mode('导数是什么？', style)
    runner = DiscussionRunner(conversation_id='synthetic', task_id='synthetic',
        question='导数是什么？', participants=['alex', 'mia'],
        teaching_plan={'preference_applied': {'style': style}})
    assert not runner.concise_mode


@pytest.mark.parametrize('question,answer', SIMPLE)
@pytest.mark.parametrize('planned', [True, False])
def test_real_scheduler_keeps_primary_concise_and_schedules_reviewer(monkeypatch, question, answer, planned):
    _, provider, bus, _ = setup(monkeypatch, question, [decision(answer)])
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=question, participants=['alex', 'mia', 'ethan'],
        teaching_plan=plan.to_dict() if planned else None)

    async def noop(*args, **kwargs):
        pass

    monkeypatch.setattr(runner, '_persist_quality_report', noop)

    async def execute():
        state = {'messages': []}
        dispatched = await runner._dispatch(state)
        state.update(dispatched.update)
        result = await runner._agent_turn(state)
        assert result.goto == 'agent_turn'
        state.update(result.update)
        if result.goto == 'finalize':
            await runner._finalize(state)

    asyncio.run(execute())
    assert len(provider.requests) == 1
    assert len(bus.published) == 1
    assert bus.published[0]['content'] == answer
    assert bus.published[0]['metadata']['response_mode'] == 'standard'
    assert bus.published[0]['metadata']['answer_style'] == 'adaptive'


def test_simple_task_keeps_selected_agent_and_fallback_does_not_expand():
    plan = plan_teaching(PlanningInput(question='winter是什么意思？', participants=['mia']))
    assert [item['agent_id'] for item in plan.agents] == ['mia']


def test_explicit_expansion_keeps_collaboration_and_detailed_style():
    plan = plan_teaching(PlanningInput(question='什么是导数？请详细解释并举例',
                                      participants=['alex', 'mia', 'ethan']))
    assert len(plan.agents) == 2
    assert plan.collaborate
    assert plan.answer_style == 'detailed'
