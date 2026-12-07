"""Synthetic acceptance: collaboration and answer length are independent."""
import asyncio
import copy
import json

import pytest

from app.agents.adaptive_routing import route_task
from app.agents.discussion import DiscussionRunner
from app.services import teaching_planner
from app.services.teaching_planner import PlanningInput, plan_teaching, safe_plan_teaching
from test_learning_delivery import setup, decision


@pytest.mark.parametrize('question', [
    'winter是什么意思', '2+3=?', '7是质数吗', '什么是导数',
    '解释导数的几何意义', '详细解释导数的几何意义', '讲解这页PPT',
    '检索指定资料并给出摘要与引用', '查询本课程的先修课程',
    '给我本周复习建议', '介绍数据分析师岗位', '准备学生会议材料',
])
def test_all_tasks_select_primary_and_reviewer(question):
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    assert plan.collaborate
    assert len(plan.agents) >= 2
    assert plan.synthesis['required']
    assert 'task_level' not in plan.to_dict()
    assert 'task_level_version' not in plan.to_dict()


@pytest.mark.parametrize('question', [
    '请推导OLS公式', '请检查原作业答案，不要出新题',
    '请调试这段Python代码', '请给三道难度递增练习并附答案',
    '综合分析多份课件', '请核验多篇文献中的来源冲突',
    '制定科研选题与实验方案', '制定长期个性化学习计划',
    '汇总全班学情并生成报告', '做一份完整的备课方案',
    '制定职业路径与能力差距分析', '进行校企需求匹配并制定合作项目方案',
])
def test_real_verification_or_composite_work_has_different_roles(question):
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    assert plan.collaborate
    assert 2 <= len(plan.agents) <= 3
    assert len({a['role'] for a in plan.agents}) == len(plan.agents)
    assert plan.synthesis['required']


@pytest.mark.parametrize('base,collaborate', [('解释导数', True), ('给出跨课程迁移方案', True)])
def test_length_does_not_control_collaboration(base, collaborate):
    brief = route_task('简短' + base)
    detailed = route_task('详细' + base)
    assert brief.collaborate == detailed.collaborate == collaborate
    assert brief.answer_style == 'brief'
    assert detailed.answer_style == 'detailed'


def test_relation_query_selects_authorized_owner():
    plan = plan_teaching(PlanningInput(question='查询当前课程先修关系', participants=['alex', 'mia']))
    assert [a['agent_id'] for a in plan.agents] == ['mia', 'alex']


def test_never_adds_unselected_agent():
    plan = plan_teaching(PlanningInput(question='制定研究方案', participants=['mia']))
    assert [a['agent_id'] for a in plan.agents] == ['mia']
    assert not plan.synthesis['required']


@pytest.mark.parametrize('question,expected', [('winter什么意思', True), ('详细解释导数', True), ('制定研究方案', True)])
def test_fallback_preserves_routing(monkeypatch, question, expected):
    def broken(*args, **kwargs):
        raise RuntimeError('synthetic failure')
    monkeypatch.setattr(teaching_planner, 'plan_teaching', broken)
    plan = safe_plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    assert plan.scheduler_fallback
    assert plan.collaborate == expected
    assert len(plan.agents) == (2 if expected else 1)


@pytest.mark.parametrize('question,collaborate', [
    ('winter是什么意思', True), ('详细解释导数的几何意义', True),
    ('简短给出跨课程迁移方案', True), ('详细给出跨课程迁移方案', True),
])
@pytest.mark.parametrize('legacy', [True, False])
def test_runtime_ignores_obsolete_numeric_tiers(monkeypatch, question, collaborate, legacy):
    _, provider, bus, _ = setup(monkeypatch, question, [decision('本题的实际回答。')])
    snapshot = {'task_level': 1 if collaborate else 3,
                'agents': [{'agent_id': a} for a in ['alex', 'mia', 'ethan']],
                'synthesis': {'required': True, 'agent_id': 'alex'}} if legacy else None
    original = copy.deepcopy(snapshot)
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=question, participants=['alex', 'mia', 'ethan'], teaching_plan=snapshot)
    async def execute():
        state = {'messages': []}
        command = await runner._dispatch(state)
        state.update(command.update)
        command = await runner._agent_turn(state)
        assert command.goto == ('agent_turn' if collaborate else 'finalize')
    asyncio.run(execute())
    assert snapshot == original
    assert len(provider.requests) == len(bus.published) == 1
    assert bus.published[0]['metadata']['collaborate'] == collaborate
    assert 'task_level' not in bus.published[0]['metadata']


@pytest.mark.parametrize('prefix,style', [('简短', 'brief'), ('详细', 'detailed')])
def test_collaboration_produces_integrated_answer_with_requested_style(monkeypatch, prefix, style):
    question = prefix + '给出跨课程迁移方案'
    final = '将已有课程知识映射到目标任务，并核验适用条件。'
    _, provider, bus, _ = setup(monkeypatch, question, [decision('整理课程知识映射。'),
        json.dumps({'action': 'FINISH', 'content': '核验映射的适用条件。'}, ensure_ascii=False),
        json.dumps({'content': final}, ensure_ascii=False)])
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=question, participants=['alex', 'mia'], teaching_plan=plan.to_dict())
    async def noop(*args, **kwargs):
        pass
    monkeypatch.setattr(runner, '_persist_quality_report', noop)
    async def execute():
        state = {'messages': []}
        command = await runner._dispatch(state)
        state.update(command.update)
        for _ in range(2):
            command = await runner._agent_turn(state)
            messages = state['messages'] + command.update.get('messages', [])
            state.update(command.update)
            state['messages'] = messages
        assert command.goto == 'finalize'
        await runner._finalize(state)
    asyncio.run(execute())
    assert len(provider.requests) == 3
    assert bus.published[-1]['content'] == final
    assert bus.published[-1]['metadata']['answer_style'] == style
    assert bus.published[-1]['metadata']['synthesis']
