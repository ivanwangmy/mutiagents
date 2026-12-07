"""No real model usage: exercise the actual planner and scheduling path."""
import asyncio

import pytest

from app.services.teaching_planner import PlanningInput, plan_teaching, is_standalone_arithmetic
from test_learning_delivery import setup, run_turn, decision
from app.agents.discussion import DiscussionRunner


@pytest.mark.parametrize('question', ['2+3=?', '1+1=？', '(12-2)÷5', '0.5 × 8'])
def test_arithmetic_has_primary_and_reviewer(question):
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia', 'ethan']))
    assert plan.problem_type == 'calculation'
    assert [a['agent_id'] for a in plan.agents] == ['alex', 'mia']
    assert plan.synthesis['required']


@pytest.mark.parametrize('question', [
    '为什么1+1=2？请分别讨论', '请推导需求函数并核验条件',
    '只要提示，不要答案：2+3=?', '根据上一页计算2+3',
])
def test_context_and_explicit_requests_keep_normal_planning(question):
    assert not is_standalone_arithmetic(question)


def test_selected_single_agent_preserved():
    plan = plan_teaching(PlanningInput(question='2+3=?', participants=['mia']))
    assert [a['agent_id'] for a in plan.agents] == ['mia']
    assert not plan.synthesis['required']


def test_first_answer_schedules_reviewer_without_immediate_summary(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '2+3=?', [decision('2+3=5。')])
    plan = plan_teaching(PlanningInput(question=runner.question, participants=['mia', 'ethan']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=runner.question, participants=['mia', 'ethan'], teaching_plan=plan.to_dict())

    async def noop(*args, **kwargs):
        pass

    monkeypatch.setattr(runner, '_persist_quality_report', noop)
    result = run_turn(runner)
    assert result.goto == 'agent_turn'
    assert result.update['active_agent'] == 'ethan'
    assert len(provider.requests) == 1
    assert len(bus.published) == 1
    assert bus.published[0]['content'] == '2+3=5。'
