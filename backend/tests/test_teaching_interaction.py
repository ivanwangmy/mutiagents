"""Synthetic policy and scripted-provider integration checks; no live calls.

Scripted outputs verify wiring/delivery, not autonomous model question quality.
"""
import asyncio
import json

import pytest

from app.agents.discussion import DiscussionRunner
from app.agents.interaction_policy import interaction_mode
from app.services.teaching_planner import PlanningInput, plan_teaching
from test_learning_delivery import PRODUCT, decision, run_turn, setup


@pytest.mark.parametrize('question,style,expected', [
    ('导数是什么？', 'auto', 'adaptive'),
    ('我还是没听懂', 'auto', 'diagnose'),
    ('这一步为什么错？', 'auto', 'diagnose'),
    ('只要提示，不要答案', 'auto', 'hint'),
    ('讲解这题', 'hint_first', 'hint'),
    ('不要追问，解释导数', 'auto', 'essential_only'),
    ('不需要再问我，直接回答', 'auto', 'essential_only'),
    ('只给答案', 'auto', 'essential_only'),
    ('简洁回答：什么是导数？', 'auto', 'essential_only'),
])
def test_contextual_mode(question, style, expected):
    assert interaction_mode(question, style=style) == expected


def test_concept_answer_and_one_question_publish_in_existing_call(monkeypatch):
    body = '导数表示某一点的瞬时变化率。曲线上某点的导数在几何上表示什么？'
    runner, provider, bus, _ = setup(monkeypatch, '解释一下导数', [decision(body)])
    run_turn(runner)
    assert bus.published[0]['content'] == body
    assert len(provider.requests) == 1
    assert provider.requests[0][1]['tools'] is None


def test_feedback_and_previous_question_reach_provider(monkeypatch):
    question = '切线斜率，但我不懂斜率怎么计算'
    body = '对，几何上是切线斜率。计算时先求函数的导数，再代入该点横坐标。'

    def reply(messages):
        user = messages[-1]['content']
        assert '导数在几何上表示什么' in user
        assert question in user
        return decision(body)

    runner, provider, bus, _ = setup(monkeypatch, question, [reply])
    run_turn(runner, messages=[
        {'id': 'old-a', 'sender_type': 'agent', 'sender_agent_id': 'mia',
         'message_type': 'discussion', 'content': '导数在几何上表示什么？'},
        {'id': 'old-u', 'sender_type': 'user', 'message_type': 'discussion', 'content': question},
    ])
    assert bus.published[0]['content'] == body
    assert len(provider.requests) == 1


@pytest.mark.parametrize('question,body', [
    ('解释导数，不要追问', '导数描述函数在某一点的瞬时变化率。'),
    ('简洁回答：2+3=?', '5。'),
    ('只要提示，不要答案：x+2=5怎么做？', '先考虑怎样消去等号左边的常数项。'),
    ('不知道，先不管上一问了。翻译：Good morning.', '早上好。'),
    ('不必生成其他练习，只核对原答案', '请提供原题和已有答案。'),
])
def test_limits_and_skip_preserve_delivery_without_added_call(monkeypatch, question, body):
    runner, provider, bus, _ = setup(monkeypatch, question, [decision(body)])
    run_turn(runner)
    assert len(provider.requests) == 1
    assert bus.published[0]['content'] == body


def test_required_products_not_replaced_by_question(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '给三道练习和答案', [decision(PRODUCT)])
    run_turn(runner)
    assert bus.published[0]['content'] == PRODUCT
    assert len(provider.requests) == 1


def test_collaboration_keeps_one_public_question(monkeypatch):
    question = '解释一下导数'
    body = '导数表示某一点的瞬时变化率。它在几何上表示什么？'
    _, provider, bus, _ = setup(monkeypatch, question, [
        decision(body), json.dumps({'action': 'WAIT', 'content': ''}),
    ])
    plan = plan_teaching(PlanningInput(question=question, participants=['alex', 'mia']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=question, participants=['alex', 'mia'], teaching_plan=plan.to_dict())

    async def noop(*args, **kwargs):
        pass

    monkeypatch.setattr(runner, '_persist_quality_report', noop)

    async def execute():
        state = {'messages': []}
        state.update((await runner._dispatch(state)).update)
        for _ in range(2):
            command = await runner._agent_turn(state)
            history = state['messages'] + command.update.get('messages', [])
            state.update(command.update)
            state['messages'] = history
        await runner._finalize(state)

    asyncio.run(execute())
    assert len(provider.requests) == 2
    assert [item['content'] for item in bus.published] == [body]
