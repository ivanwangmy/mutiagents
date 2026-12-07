"""Known real failures become development regressions, synthetic mocks only."""
import asyncio
import json

import pytest

from app.agents.evidence_semantics import linear_observation_conflicts, numeric_value, reasoning_gaps, course_claim_gaps
from app.agents.learning_delivery import delivery_gaps, exercise_blocks, has_exercise_stem
from app.agents.discussion import DiscussionRunner
from app.tools.base import ToolResult
from test_evidence_semantics import RELATIONS
from test_learning_delivery import setup, run_turn, decision, tool_response, PRODUCT


@pytest.mark.parametrize('body',[
    '第2题：需求函数Q=120-2P。P=20 时 Q=120-2×20=80。',
    'Q=90-2.5P，P=12时Q=90-2.5*12=60。',
    'Q=120-2P，P=20时Q=(120-40)=80。',
])
def test_arithmetic_chain_not_first_literal(body):
    assert not linear_observation_conflicts(body)


def test_wrong_final_equality_detected():
    assert linear_observation_conflicts('Q=120-2P，P=20时Q=120-2×20=90。')
    assert not linear_observation_conflicts('Q=120-2P，P=20时Q=120-2P。')


@pytest.mark.parametrize('expression',['__import__("os")','2**999999','1/0','a+1','1e99'])
def test_arithmetic_parser_is_bounded(expression):
    assert numeric_value(expression) is None


def test_solution_does_not_supply_missing_stem():
    bad='第3题（弹性+收入决策）——Q=120-2P，P=25。\n答案：先计算Q=70，再求收入。'
    assert not has_exercise_stem(bad)
    assert not exercise_blocks(bad)
    gaps=delivery_gaps('请生成三道练习和答案',bad,[])
    assert any('明确题干' in g for g in gaps)
    assert has_exercise_stem('给定Q=120-2P，P=25。求弹性并判断收入方向？\n答案：…')


def test_demand_word_and_title_are_not_question_instructions():
    # Exact historical mechanism: “需求” contains 求, and titles can say 计算.
    bad='（弹性 + 收入决策）**——Q=120-2P，P=25\n- R(P)=120P-2P²\n- 向下倾斜需求曲线上，局部E<1时提价使收入增加\n答案：P*=30。'
    assert not has_exercise_stem(bad)
    assert not has_exercise_stem('（计算与类型判断）**\nQ=120-2P，P=25。\n答案：0.71。')


def test_only_missing_third_exercise_is_repaired(monkeypatch):
    bad=PRODUCT.replace('判断 E(X²) 是否等于 E(X)²，并说明原因？','E(X²) 与 E(X)²。')
    runner,provider,bus,_=setup(monkeypatch,'请给三道练习和答案',[decision(bad),decision(PRODUCT)])
    result=run_turn(runner)
    assert result.update['delivery_repairs']==1 and len(provider.requests)==2
    assert bus.published[0]['content']==PRODUCT
    assert '第3题' in provider.requests[1][0][-1]['content']


def test_incomplete_after_one_repair_explicitly_fails(monkeypatch):
    bad='第1题：求2+2？答案：4。\n第2题：求3+3？答案：6。\n第3题：Q=120-2P。\n答案：求收入可得…'
    runner,provider,bus,broker=setup(monkeypatch,'请给三道练习和答案',[decision(bad)]*2)
    result=run_turn(runner)
    assert len(provider.requests)==2 and result.update['delivery_repairs']==1
    assert bus.published[0]['metadata']['publication_check']['status']=='unverified'
    assert '未通过发布前核验' in bus.published[0]['content']
    assert any(e['event_type']=='publication_check_failed' for e in broker.events)


def test_unsupported_early_course_names_never_become_public(monkeypatch):
    bad='先修课程有两门：关系数据与SQL、随机变量与分布。'
    good='目前只有知识点关系，尚未取得课程关系证据，不能确认先修课程名称。'
    runner,provider,bus,_=setup(monkeypatch,'查询本课先修课程',[decision(bad),decision(good)])
    result=run_turn(runner)
    assert result.update['delivery_repairs']==1
    assert all('先修课程有两门' not in row['content'] for row in bus.published)
    assert bus.published[0]['content']==good


def test_unresolved_course_claim_is_not_certified(monkeypatch):
    bad='先修课程为矩阵分解。'
    runner,provider,bus,_=setup(monkeypatch,'查询先修课程',[decision(bad)]*2)
    run_turn(runner)
    assert len(provider.requests)==2
    assert bus.published[0]['metadata']['publication_check']['status']=='unverified'
    assert '先修课程为矩阵分解' not in bus.published[0]['content']


def test_checkpoint_evidence_reused_without_extra_query(monkeypatch):
    body='已记录先修课程为合成课程乙，正式课程代码未提供。'
    runner,provider,bus,_=setup(monkeypatch,'查询先修课程',[decision(body)])
    run_turn(runner,publication_evidence=[RELATIONS])
    assert len(provider.requests)==1 and bus.published[0]['content']==body
    assert 'synthetic-entity-B' in provider.requests[0][0][-1]['content']


def test_missing_code_does_not_bypass_name_gate_or_disqualify_entity():
    assert course_claim_gaps('查询先修课程','先修课程为矩阵分解，课程代码未知。',[])
    assert not course_claim_gaps('查询先修课程','先修课程为**合成课程乙**，内部标识**synthetic-entity-B**，课程代码未知。',[RELATIONS])
    assert not course_claim_gaps('查询先修课程','先修课程：\n- 合成课程乙',[RELATIONS])
    assert course_claim_gaps('查询先修课程','先修课程为**合成课程乙**、**矩阵分解**。',[RELATIONS])


def test_failed_course_tool_does_not_supply_evidence():
    assert course_claim_gaps('查询先修课程','先修课程为合成课程乙。',[{**RELATIONS,'ok':False}])


def test_checkpoint_only_contains_filtered_course_evidence(monkeypatch):
    runner,_,_,_=setup(monkeypatch,'查询先修课程',[])
    runner._remember_publication_evidence('course_relation_query',ToolResult(ok=True,result={**RELATIONS,'caller':{'user_id':'not-needed'}}))
    assert 'caller' not in runner._publication_evidence[0]
    assert runner._publication_evidence[0]['prerequisites']==RELATIONS['prerequisites']


@pytest.mark.parametrize('text',[
    '与B斜率相同但截距不同，是两条平行线。',
    '根据这两个点可得A与B都是直线。',
])
def test_two_points_do_not_prove_global_linearity(text):
    assert reasoning_gaps('A只有两个观测点，核验A与B。',text)


@pytest.mark.parametrize('bad',[
    '斜率同为-5，截距不同，因此是两条平行但不同的需求曲线。',
    'A对应 Q=120-5P，B是 Q=200-5P。',
    'A两点确定的直线为Q=120-5P，B为Q=200-5P，是两条平行但不同的需求曲线。',
])
def test_real_run_rephrased_unsupported_inference_is_rejected(bad):
    question='核对已有练习：A为独立情境，P从6到10，Q从90降到70；B是另一情境：Q=200-5P。'
    assert reasoning_gaps(question,bad)


def test_conditional_fitted_line_does_not_invent_actual_curve():
    question='核对A：P从6到10，Q从90降到70；B：Q=200-5P。'
    assert not reasoning_gaps(question,'若额外假设A线性，则拟合直线为Q=120-5P；原题并未给出该假设。')


def test_forbidden_new_self_check_is_not_published(monkeypatch):
    question='核验原题即可，不必生成其他练习。'
    bad='原答案计算正确。一个可自查的边界问题：如果把价格改为20，弹性是多少？'
    good='原答案计算正确。'
    runner,provider,bus,_=setup(monkeypatch,question,[decision(bad),decision(good)])
    run_turn(runner)
    assert len(provider.requests)==2 and bus.published[0]['content']==good


@pytest.mark.parametrize('text',[
    '两个点不能证明A与B是平行直线。',
    '若额外假设A线性，则可比较两条平行线。',
    '只能计算割线斜率，无法确定整条曲线。',
])
def test_conditional_and_unknown_explanations_allowed(text):
    assert not reasoning_gaps('A只有两个观测点。',text)


def test_math_repair_is_visible_and_bounded(monkeypatch):
    bad='因此A和B是两条平行线。'
    good='两点只能确定割线斜率，不足以证明A整条曲线线性；不能断言平行。'
    runner,provider,bus,_=setup(monkeypatch,'A只有两个观测点，判断推理',[decision(bad),decision(good)])
    result=run_turn(runner)
    assert len(provider.requests)==2 and result.update['delivery_repairs']==1
    assert bus.published[0]['content']==good


def test_synthesis_cannot_reintroduce_missing_stem_or_bad_course(monkeypatch):
    runner,provider,bus,_=setup(monkeypatch,'查询先修课程',[])
    asyncio.run(runner._publish(agent_id='mia',message_type='conclusion',content='先修课程为矩阵分解。',
        receiver=None,decision={'action':'FINISH'},reply_to=None,extra={'synthesis':True}))
    assert not provider.requests
    assert bus.published[0]['metadata']['publication_check']['status']=='unverified'


def test_ordinary_explanation_needs_no_extra_call(monkeypatch):
    body='导数衡量局部变化率；几何上是切线斜率。例如匀速运动中，位置对时间的导数就是速度。'
    runner,provider,bus,_=setup(monkeypatch,'解释导数并举例',[decision(body)])
    run_turn(runner)
    assert len(provider.requests)==1 and bus.published[0]['content']==body
