"""Synthetic behavioral regression; no live Provider or student records."""
import copy
import json

import pytest

from app.agents.evidence_semantics import (
    linear_observation_conflicts, present_evidence, semantic_gaps,
)
from app.agents.learning_delivery import exercise_request
from app.services.teaching_context import TeachingContext, render_for_agent
from test_learning_delivery import setup, run_turn, decision, tool_response, PRODUCT


RELATIONS = {'ok':True, 'direction':'prerequisite',
    'course':{'name':'合成课程甲','curriculum_course_id':'synthetic-entity-A','term':'TEST-term-31'},
    'curriculum_course':{'id':'synthetic-entity-A','name':'合成课程甲'},
    'prerequisites':[{'curriculum_course_id':'synthetic-entity-B','name':'合成课程乙'}],
    'follow_ups':[],'knowledge_relations':[]}


def test_entity_id_not_published_as_course_code(monkeypatch):
    good='已记录的先修课程为合成课程乙；内部实体标识 synthetic-entity-B，正式课程代码未提供。'
    runner, provider, bus, _ = setup(monkeypatch, '查询先修课程，区分实体标识与代码',
        [tool_response('course_relation_query'),decision('先修课程为合成课程乙（课程代码 synthetic-entity-B）。'),decision(good)],
        tool_result=RELATIONS,tool_name='course_relation_query')
    result=run_turn(runner)
    assert result.update['delivery_repairs']==1
    assert bus.published[0]['content']==good
    assert len(provider.requests)==3
    # The public draft with the actual error was not published.
    assert all('课程代码 synthetic-entity-B' not in row['content'] for row in bus.published)


def test_no_course_code_does_not_disqualify_course_entity(monkeypatch):
    good='合成课程乙是课程关系表中的课程实体；课程代码未提供，但不影响这条已记录先修关系。'
    runner, provider, bus, _ = setup(monkeypatch, '查询先修课程',
        [tool_response('course_relation_query'),decision(good)],tool_result=RELATIONS,tool_name='course_relation_query')
    run_turn(runner)
    assert bus.published[0]['content']==good
    assert len(provider.requests)==2
    payload=json.loads(provider.requests[1][0][-1]['content'])
    assert payload['interpretation']['entity_type']=='curriculum_course'


@pytest.mark.parametrize('direction,excluded',[
    ('prerequisite',['follow_ups','knowledge_relations']),
    ('successor',['prerequisites','knowledge_relations']),
    ('related',['prerequisites','follow_ups']),('all',[])])
def test_direction_omission_explicit_without_changing_tool_evidence(direction,excluded):
    original={'ok':True,'result':{**RELATIONS,'direction':direction}}
    saved=copy.deepcopy(original)
    presented=present_evidence(original,'course_relation_query')
    assert presented['result']==saved['result'] and original==saved
    assert presented['interpretation']['excluded_by_direction']==excluded
    assert 'course_code' not in presented['result']['prerequisites'][0]


def test_failure_is_not_presented_as_relation_evidence():
    p={'ok':False,'error':'permission denied'}
    assert present_evidence(p,'course_relation_query')==p
    assert present_evidence({'ok':True,'result':{'ok':False}},'course_relation_query')=={'ok':True,'result':{'ok':False}}


def test_context_labels_only_knowledge_point_relations():
    ctx=TeachingContext(user_id='synthetic',user_role='student',scene='discussion',conversation_id='synthetic',
        prerequisites=[{'point':{'name':'矩阵分解'},'relation_type':'prerequisite','evidence':'SYNTHETIC knowledge link'}])
    text=render_for_agent(ctx,'alex')
    assert '仅知识点层面，不是培养方案先修课程' in text and '矩阵分解' in text
    empty=render_for_agent(TeachingContext(user_id='s',user_role='student',scene='discussion',conversation_id='c'),'alex')
    assert '不代表课程关系表或整个资料库无记录' in empty


def test_explicit_linear_point_conflict_exact_fraction():
    issues=linear_observation_conflicts('Q=90-2.5P，P=12时Q=65。')
    assert issues[0]['expected_q']=='60'
    assert not linear_observation_conflicts('Q=90-2.5P，P=12时Q=60。')


def test_individually_correct_math_still_detects_shared_scenario_conflict():
    body='三题共用 Q=120-2P。\n第1题：P从10升到12、Q从100降到80，求弧弹性？答案：11/9。\n第2题：Q=120-2P，在P=20求点弹性？答案：0.5。'
    issues=linear_observation_conflicts(body)
    assert len(issues)==1 and issues[0]['expected_q']=='96'


def test_independent_exercises_are_not_forced_into_common_function():
    body='各题独立。\n第1题：独立情境，P从6升到9、Q从60降到45，求弧弹性？\n第2题：另一情境 Q=90-2P，P=15时Q=60。'
    assert not linear_observation_conflicts(body)
    assert not linear_observation_conflicts('本题参数不满足 Q=90-2P，P=15时Q=45 有冲突。')


def test_conflict_repaired_before_publication(monkeypatch):
    bad='题1：Q=90-2P，P=15时Q=45，求收入？答案：675。'
    good='题1：原条件不相容：Q=90-2P 在 P=15 应为 Q=60，不能把给定45代入后声称满足该函数。'
    runner,provider,bus,_=setup(monkeypatch,'核验给定题目的计算与条件',[decision(bad),decision(good)])
    result=run_turn(runner)
    assert bus.published[0]['content']==good
    assert result.update['delivery_repairs']==1 and len(provider.requests)==2


def test_semantic_repair_does_not_exceed_existing_limit(monkeypatch):
    bad='题1：Q=90-2P，P=15时Q=45，求收入？答案：675。'
    runner,provider,bus,broker=setup(monkeypatch,'核验题目的计算与条件',[decision(bad),decision(bad)])
    result=run_turn(runner)
    assert result.update['delivery_repairs']==1 and len(provider.requests)==2
    assert any(e['event_type']=='delivery_incomplete' for e in broker.events)


def test_do_not_generate_when_user_only_checks_existing_work(monkeypatch):
    question='请核验下面练习及答案，暂不重新出题。'
    assert not exercise_request(question)
    runner,provider,bus,_=setup(monkeypatch,question,[decision('已核验：原题的函数与给定观测值不相容。')])
    run_turn(runner)
    assert len(provider.requests)==1
    assert provider.requests[0][1].get('tool_choice') is None


@pytest.mark.parametrize('text',['不要出题，只复核答案','无需生成练习，解释定义','只要提示，不要出题'])
def test_negated_generation_intent(text):
    assert not exercise_request(text)


def test_explicit_new_generation_after_no_answer_is_retained():
    assert exercise_request('不要给答案，但请出两道练习题')


def test_missing_fields_not_fabricated_in_presentation():
    p=present_evidence({'ok':True,'result':RELATIONS},'course_relation_query')
    assert p['result']['course']['term']=='TEST-term-31'
    assert 'version_code' not in p['result']['course']
    assert 'course_code' not in p['result']['curriculum_course']


def test_actual_code_is_not_flagged_as_internal_id():
    r={**RELATIONS,'prerequisites':[{'curriculum_course_id':'entity-Z','course_code':'TEST-101','name':'课程Z'}]}
    assert not semantic_gaps('课程Z（课程代码 TEST-101）',[r])


def test_unparsed_equations_remain_unknown():
    assert not linear_observation_conflicts('Q=sin(P)，P=1时Q=99。')
