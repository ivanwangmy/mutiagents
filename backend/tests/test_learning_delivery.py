"""Synthetic local fixtures. No real calls and no evidence of teaching efficacy."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from app.agents import discussion
from app.agents.discussion import DiscussionRunner, parse_decision
from app.agents.learning_delivery import (
    ARTIFACT_CHARS, delivery_gaps, exercise_blocks, repeated_operations, tool_message,
)
from app.agents.registry import registry
from app.model.base import ModelError, ModelResponse, ModelUsage, ToolCallRequest
from app.tools.base import ToolDefinition, ToolResult
from test_quality_finalize import FakeBus, FakeBroker


def decision(body):
    return json.dumps({'action': 'RESPOND', 'content': body}, ensure_ascii=False)


PRODUCT = '''复习清单：先复习离散分布的条件，再计算期望并核对单位。
第1题：SYNTHETIC：随机变量 X 取 0、1，各概率为 1/2。求 E(X)？
答案：E(X)=0×1/2+1×1/2=1/2。
第2题：SYNTHETIC：给定 E(X)=1/2，求 E(2X+1) 并说明理由？
答案：利用线性性得 2×1/2+1=2。
第3题：SYNTHETIC：判断 E(X²) 是否等于 E(X)²，并说明原因？
答案：E(X²)=1/2，E(X)²=1/4，不相等。'''
ITEMS = [
    {'question': '随机变量 X 取 0、1，各概率为 1/2。求 E(X)？', 'answer': '1/2'},
    {'question': '给定 E(X)=1/2，求 E(2X+1) 并说明理由？', 'answer': '2'},
    {'question': '判断 E(X²) 是否等于 E(X)²，并说明原因？', 'answer': '不相等'},
]


class Provider:
    supports_native_tools = True

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    async def complete(self, messages, **kwargs):
        self.requests.append((list(messages), kwargs))
        assert self.replies, 'Unexpected extra model call'
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(messages)
        if isinstance(reply, ModelResponse):
            return reply
        return ModelResponse(content=reply, finish_reason='stop', model='mock', usage=ModelUsage(prompt_tokens=10, completion_tokens=10))


def setup(monkeypatch, question, replies, *, tool_result=None, tool_name='exercise_generate'):
    provider = Provider(replies)
    bus, broker = FakeBus(), FakeBroker()

    async def noop(*args, **kwargs):
        return []

    monkeypatch.setattr(discussion.memory_manager, 'retrieve', noop)
    monkeypatch.setattr(discussion.experience_manager, 'retrieve', noop)
    monkeypatch.setattr(DiscussionRunner, '_load_student_memories', noop)
    monkeypatch.setattr(DiscussionRunner, '_record_decision', noop)
    monkeypatch.setattr(discussion, 'message_bus', bus)
    monkeypatch.setattr(discussion, 'event_broker', broker)
    monkeypatch.setattr(discussion, 'model_registry', SimpleNamespace(get=lambda **kw: provider))

    async def handler(arguments):
        return tool_result

    tools = {tool_name: ToolDefinition(name=tool_name, description='Synthetic',
             parameters={'type': 'object', 'properties': {}}, handler=handler)} if tool_result else {}
    monkeypatch.setattr(discussion.tool_permission_manager, 'tools_for', lambda *a, **kw: tools)

    async def batch(**kwargs):
        result = tool_result if isinstance(tool_result, ToolResult) else ToolResult(ok=True, result=tool_result)
        for call in kwargs['calls']:
            kwargs['context'].record(call.name, ok=result.ok)
        return [result for _ in kwargs['calls']]

    monkeypatch.setattr(discussion.tool_executor, 'execute_batch', batch)
    runner = DiscussionRunner(conversation_id='synthetic-conv', task_id='synthetic-task',
        question=question, participants=['mia'])
    return runner, provider, bus, broker


def run_turn(runner, **state):
    return asyncio.run(runner._agent_turn({'active_agent': 'mia', 'started_at': time.monotonic(), **state}))


def tool_response(name='exercise_generate'):
    return ModelResponse(content='', finish_reason='tool_calls', tool_calls=[ToolCallRequest(id='synthetic-call',
        name=name, arguments={'kind': 'practice', 'count': 3})],
        usage=ModelUsage(prompt_tokens=10, completion_tokens=10))


def test_actual_products_published_without_extra_call(monkeypatch):
    runner, provider, bus, broker = setup(monkeypatch, '帮我复习并给三道练习题和答案', [decision(PRODUCT)])
    result = run_turn(runner)
    assert len(provider.requests) == 1
    assert len(exercise_blocks(bus.published[0]['content'])) == 3
    assert '1/2' in bus.published[0]['content'] and '1/4' in bus.published[0]['content']
    assert result.update['completion_tokens'] == 10
    assert not any(e['event_type'] == 'delivery_repair_started' for e in broker.events)


def test_promise_triggers_actual_tool_execution_before_publication(monkeypatch):
    runner, provider, bus, broker = setup(monkeypatch, '帮我复习并给三道练习题和答案',
        [decision('先做一次检索确认，再给你复习路径和练习。'), tool_response(), decision(PRODUCT)],
        tool_result={'generated': True, 'items': ITEMS, 'sources': [{'source_id': 'SYNTHETIC'}]})
    result = run_turn(runner)
    assert len(provider.requests) == 3
    assert result.update['delivery_repairs'] == 1
    assert result.update['tool_success_counts']['exercise_generate'] == 1
    assert len(bus.published) == 1 and '第3题' in bus.published[0]['content']
    assert any(e['event_type'] == 'tool_completed' for e in broker.events)


def test_tool_success_missing_body_repaired_once(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '请出三道练习题，给出答案',
        [tool_response(), decision('题目已经准备好。'), decision(PRODUCT)],
        tool_result={'generated': True, 'items': ITEMS})
    result = run_turn(runner)
    assert result.update['delivery_repairs'] == 1
    assert len(exercise_blocks(bus.published[0]['content'])) == 3


def test_persistent_promise_is_not_an_infinite_loop(monkeypatch):
    runner, provider, _, broker = setup(monkeypatch, '帮我复习', [decision('先去检索确认。')] * 2)
    result = run_turn(runner)
    assert len(provider.requests) == 2
    assert result.update['delivery_repairs'] == 1
    assert any(e['event_type'] == 'delivery_incomplete' for e in broker.events)


def test_repair_limit_survives_other_agent_turn(monkeypatch):
    runner, provider, _, _ = setup(monkeypatch, '帮我复习', [decision('先去检索确认。')])
    result = run_turn(runner, delivery_repairs=1)
    assert len(provider.requests) == 1 and result.update['delivery_repairs'] == 1


@pytest.mark.parametrize('body', ['没有找到相关资料，不能无依据出题。', '权限不足，无法查询其他课程资料。', '检索失败，不能声称已经核实。'])
def test_unavailable_evidence_does_not_trigger_invented_completion(monkeypatch, body):
    runner, provider, bus, _ = setup(monkeypatch, '请出三道练习题', [decision(body)])
    run_turn(runner)
    assert len(provider.requests) == 1 and bus.published[0]['content'] == body


def test_model_failure_propagates_without_placeholder_answer(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '请出题', [ModelError('timeout', kind='timeout')])
    with pytest.raises(ModelError):
        run_turn(runner)
    assert not bus.published and len(provider.requests) == 1


def test_existing_model_call_cap_prevents_repair(monkeypatch):
    runner, provider, _, _ = setup(monkeypatch, '帮我复习', [decision('先去检索确认。')])
    monkeypatch.setattr(discussion.settings, 'task_max_model_calls', 1)
    run_turn(runner)
    assert len(provider.requests) == 1


def test_hint_only_replaces_leaked_answer_without_adding_exercises(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '只给提示，不要答案',
        [decision('答案：42'), decision('提示：先检查条件，再选择适用公式；暂时不要代入。')])
    run_turn(runner)
    assert len(provider.requests) == 2
    assert '42' not in bus.published[0]['content'] and '第1题' not in bus.published[0]['content']


def test_plain_question_does_not_gain_unnecessary_tools(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '变量命名应如何保持清晰？',
        [decision('使用表示含义的名称，统一团队约定，并避免无意义缩写。')])
    run_turn(runner)
    assert len(provider.requests) == 1 and provider.requests[0][1]['tools'] is None


def test_unrelated_professional_definition_stays_concise(monkeypatch):
    body = '独立事件满足 P(A∩B)=P(A)P(B)。若 P(B)>0，则 P(A|B)=P(A)，表示得知 B 不改变 A 的概率。'
    runner, provider, bus, _ = setup(monkeypatch, '概率论中什么是独立事件？', [decision(body)])
    run_turn(runner)
    assert len(provider.requests) == 1 and bus.published[0]['content'] == body


@pytest.mark.parametrize('result,body,event', [
    ({'generated': False, 'reason': 'no_grounding', 'sources': []}, '没有找到相关资料，不能无依据出题。', 'tool_completed'),
    (ToolResult(ok=False, error='synthetic failure'), '检索失败，本次未完成出题。', 'tool_failed'),
])
def test_actual_tool_no_hit_and_failure_remain_distinct(monkeypatch, result, body, event):
    runner, provider, bus, broker = setup(monkeypatch, '出三道练习题',
        [tool_response(), decision(body)], tool_result=result)
    run_turn(runner)
    assert len(provider.requests) == 2 and bus.published[0]['content'] == body
    assert any(e['event_type'] == event for e in broker.events)


def test_same_method_new_numbers_not_progression():
    items = [{'question': f'需求函数 Q=120-2P，求 P={p} 时点弹性并判断类型？'} for p in (20, 25, 30)]
    assert repeated_operations(items)
    body = '\n'.join(f'第{i}题：{item["question"]}\n答案：计算略。' for i, item in enumerate(items, 1))
    assert any('同法重复' in gap for gap in delivery_gaps('出三道练习题，难度递增并给答案', body,
        [{'generated': True, 'items': items}]))
    assert not repeated_operations(ITEMS)


def test_three_headings_without_questions_do_not_count():
    assert not exercise_blocks('第1题：基础\n第2题：提高\n第3题：综合')


def test_answer_correspondence_checked_per_exercise():
    body = PRODUCT.replace('答案：利用线性性得 2×1/2+1=2。', '这道留待补充。')
    assert any('对应答案' in gap for gap in delivery_gaps('三道练习题并给出答案', body,
        [{'generated': True, 'items': ITEMS}]))


def test_structured_tool_materials_retain_last_question_and_sources():
    payload = {'ok': True, 'result': {'items': ITEMS, 'sources': [{'source_id': 'SYNTHETIC', 'page': None}]}}
    text = tool_message(payload)
    assert json.loads(text) == payload
    assert 'E(X)²' in text


def test_oversized_tool_result_is_valid_json_and_marks_missing_content():
    raw = tool_message({'ok': True, 'result': {'text': 'x' * 20000, 'source_id': 'SYNTHETIC'}})
    parsed = json.loads(raw)
    assert len(raw) <= 9000 and parsed['truncated']
    assert parsed['result']['source_id'] == 'SYNTHETIC'


def test_artifact_budget_preserves_more_than_1600_characters(monkeypatch):
    body = PRODUCT + '\n逐步解释：' + '这是必要的展开步骤。' * 190
    runner, provider, bus, _ = setup(monkeypatch, '复习并给三道练习题及答案', [decision(body)])
    run_turn(runner)
    assert bus.published[0]['content'] == body and len(body) > 1600
    assert provider.requests[0][1]['max_tokens'] <= discussion.settings.max_output_tokens


def test_late_correction_is_present_in_transcript_and_final_answer(monkeypatch):
    corrected = '更正：关系数据与SQL是知识点；课程名称为合成数据库课程。此前说法有误，不能宣称原先一致。'
    runner, provider, bus, _ = setup(monkeypatch, '这门课的先修课程是什么？', [])
    runner.participants = ['mia']
    speakers = [
        {'id': 's1', 'sender_agent_id': 'mia', 'content': '先修课程为关系数据与SQL。', 'message_type': 'response'},
        {'id': 's2', 'sender_agent_id': 'mia', 'content': '补充说明。' * 100 + corrected, 'message_type': 'response'},
    ]
    transcript, _ = runner._transcript(speakers)
    assert corrected in transcript

    def synth(messages):
        assert corrected in messages[-1]['content']
        return json.dumps({'content': corrected}, ensure_ascii=False)

    provider.replies = [synth]
    update = {}
    asyncio.run(runner._synthesize({}, {'synthesis': {'agent_id': 'mia'}}, speakers, update))
    assert corrected == bus.published[0]['content']
    assert '此前说法有误' in bus.published[0]['content']


def test_generation_answer_omission_enforced_even_if_provider_ignores_request():
    from app.tools.builtin.exercise_generate import _validate_items
    items, _ = _validate_items([{'question': 'SYNTHETIC：求这一随机变量的期望？', 'answer': '42',
        'steps': ['完整步骤'], 'source_refs': ['s1']}],
        ref_map={'s1': {'source_id': 'SYNTHETIC'}}, count=1, difficulty='basic', include_answer=False)
    assert items[0]['answer'] is None and not items[0]['steps']


def test_progression_option_reaches_generation_provider(monkeypatch):
    from app.tools.builtin import exercise_generate
    provider = Provider([json.dumps({'items': ITEMS})])
    monkeypatch.setattr(exercise_generate, 'model_registry', SimpleNamespace(get=lambda **kw: provider))
    asyncio.run(exercise_generate._generate_items(kind='practice', difficulty='basic', count=3,
        include_answer=True, topic='SYNTHETIC', sources=[{'title': 'SYNTHETIC', 'content': '测试公式'}], progression=True))
    assert 'progression=true' in provider.requests[0][0][-1]['content']


def test_numbered_exercises_without_answers_are_real_gaps():
    body = '1. 已知 P(A∩B)=0.2、P(B)=0.5，求 P(A|B)。\n2. 设 X~B(5,0.2)，求 E(X) 与 Var(X)。'
    assert len(exercise_blocks(body)) == 2
    assert any('对应答案' in gap for gap in delivery_gaps('帮我复习并出练习题', body, []))
    assert not delivery_gaps('出两道练习题，不要答案', body, [])


def test_long_promise_is_still_unexecuted():
    body = '课程先修和知识点先修不同。' * 40 + '我现在用课程关系工具查询，拿到结果再回你。'
    assert any('承诺' in gap for gap in delivery_gaps('先修课程是什么', body, []))


def test_course_relation_uses_specific_authorized_tool_first(monkeypatch):
    body = '合成测试：已记录先修课程为合成数据库课程；SQL 是知识点。'
    runner, provider, bus, _ = setup(monkeypatch, '这门课的先修课程是什么？',
        [tool_response('course_relation_query'), decision(body)],
        tool_result={'ok':True,'direction':'prerequisite','prerequisites': [{'name': '合成数据库课程'}]}, tool_name='course_relation_query')
    run_turn(runner)
    assert provider.requests[0][1]['tool_choice']['function']['name'] == 'course_relation_query'
    assert provider.requests[1][1]['tool_choice'] == 'auto'
    assert bus.published[0]['content'] == body


def test_generated_exercises_require_the_grounded_generator_first(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '请出三道练习题和答案',
        [tool_response(), decision(PRODUCT)], tool_result={'generated': True, 'items': ITEMS})
    run_turn(runner)
    assert provider.requests[0][1]['tool_choice']['function']['name'] == 'exercise_generate'
    assert '第3题' in bus.published[0]['content']


def test_no_grounding_cannot_be_bypassed_by_model_generated_exercises(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '请出三道练习题',
        [tool_response(), decision(PRODUCT)],
        tool_result={'generated': False, 'reason': 'no_grounding', 'message': '未找到有权限的资料'})
    run_turn(runner)
    assert '未交付练习' in bus.published[0]['content']
    assert not exercise_blocks(bus.published[0]['content'])


def test_budget_fallback_preserves_materials_and_spent_usage(monkeypatch):
    runner, provider, bus, _ = setup(monkeypatch, '出三道练习题并给答案', [])
    state = {'model_calls': 3, 'prompt_tokens': 60000, 'completion_tokens': 2000,
             'tool_call_counts': {'exercise_generate': 1}, 'tool_success_counts': {'exercise_generate': 1}}
    result = asyncio.run(runner._wrap_up_turn(profile=registry.get('mia'), agent_id='mia', state=state,
        spent_tokens=62000, materials=[{'generated': True, 'items': ITEMS}]))
    assert len(provider.requests) == 0
    assert result.update['model_calls'] == 3 and result.update['prompt_tokens'] == 60000
    assert result.update['stop_reason'] == 'budget_material_delivery'
    assert len(exercise_blocks(bus.published[0]['content'])) == 3
    assert '答案：2' in bus.published[0]['content']


def test_numbered_solution_steps_do_not_trigger_a_false_repair(monkeypatch):
    body = PRODUCT.replace('答案：E(X)=0×1/2+1×1/2=1/2。',
        '答案：1/2。\n解析：\n1. 先写出期望的定义，然后求各可能取值对应的加权值。\n2. 计算各项并求和即可判断期望值的大小。')
    runner, provider, bus, _ = setup(monkeypatch, '请出三道练习题并给答案',
        [tool_response(), decision(body)], tool_result={'generated': True, 'items': ITEMS,
                                                     'usage': {'prompt_tokens': 100, 'completion_tokens': 120}})
    run_turn(runner)
    assert len(exercise_blocks(body)) == 3
    assert len(provider.requests) == 2
    assert bus.published[0]['content'] == body
