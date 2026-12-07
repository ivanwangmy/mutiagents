"""Scripted providers: all questions collaborate without forcing repetition."""
import asyncio
import json

import pytest

from app.agents.discussion import DiscussionRunner
from app.services.teaching_planner import PlanningInput, plan_teaching
from test_learning_delivery import setup, decision


@pytest.mark.parametrize('review', [
    {'action': 'WAIT', 'content': ''},
    {'action': 'RESPOND', 'content': '2+3=5。'},
    {'action': 'FINISH', 'content': '2+3=5。'},
])
def test_simple_answer_is_reviewed_without_repeated_publication(monkeypatch, review):
    _, provider, bus, broker = setup(monkeypatch, '2+3=?', [
        decision('2+3=5。'), json.dumps(review, ensure_ascii=False)])
    plan = plan_teaching(PlanningInput(question='2+3=?', participants=['alex', 'mia']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question='2+3=?', participants=['alex', 'mia'], teaching_plan=plan.to_dict())
    async def noop(*args, **kwargs):
        pass
    monkeypatch.setattr(runner, '_persist_quality_report', noop)
    async def execute():
        state = {'messages': []}
        dispatch = await runner._dispatch(state)
        state.update(dispatch.update)
        for _ in range(2):
            command = await runner._agent_turn(state)
            messages = state['messages'] + command.update.get('messages', [])
            state.update(command.update)
            state['messages'] = messages
        assert command.goto == 'finalize'
        await runner._finalize(state)
    asyncio.run(execute())
    assert len(provider.requests) == 2
    assert len(bus.published) == 1
    assert bus.published[0]['content'] == '2+3=5。'
    assert bus.published[0]['metadata']['response_mode'] == 'standard'
    assert not any(e['event_type'] == 'synthesis_completed' for e in broker.events)
    assert any(e['event_type'] == 'duplicate_answer_skipped' for e in broker.events) == (review['action'] != 'WAIT')


def test_reviewer_correction_is_not_suppressed_and_is_integrated(monkeypatch):
    _, provider, bus, _ = setup(monkeypatch, '2+3=?', [
        decision('2+3=6。'),
        json.dumps({'action': 'FINISH', 'content': '更正：2+3=5，前面的6有误。'}, ensure_ascii=False),
        json.dumps({'content': '更正前面的结果：2+3=5。'}, ensure_ascii=False)])
    plan = plan_teaching(PlanningInput(question='2+3=?', participants=['alex', 'mia']))
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question='2+3=?', participants=['alex', 'mia'], teaching_plan=plan.to_dict())
    async def noop(*args, **kwargs):
        pass
    monkeypatch.setattr(runner, '_persist_quality_report', noop)
    async def execute():
        state = {'messages': []}
        dispatch = await runner._dispatch(state)
        state.update(dispatch.update)
        for _ in range(2):
            command = await runner._agent_turn(state)
            messages = state['messages'] + command.update.get('messages', [])
            state.update(command.update)
            state['messages'] = messages
        await runner._finalize(state)
    asyncio.run(execute())
    assert len(provider.requests) == 3
    assert len(bus.published) == 3
    assert '6有误' in bus.published[1]['content']
    assert bus.published[-1]['content'] == '更正前面的结果：2+3=5。'
