"""Known failures and synthetic development checks. No live model calls."""
import asyncio
import copy
import json
from jsonschema import validate, ValidationError
import pytest
from app.agents.learning_delivery import exercise_request, forbid_new_exercises, repeated_operations
from app.agents.response_policy import task_tools
from app.agents.evidence_semantics import semantic_gaps
from app.tools.base import ToolDefinition
from test_learning_delivery import setup, run_turn, decision, tool_response, PRODUCT

@pytest.mark.parametrize('question',[
    '核验原题，不必生成其他练习',
    '请核对已有题目，目前不必再生成额外的练习题。',
    '不要再提供新的练习，只核验原答案',
    '先别给我安排其他测验',
    '无需重新生成三道练习题',
    '暂时不需要出任何新题',
    '不用再出题，先解释原题',
])
def test_negation_with_modifiers_blocks_generation(question):
    assert not exercise_request(question)
    assert forbid_new_exercises(question)

@pytest.mark.parametrize('question',[
    '不要给答案，但请出两道练习题',
    '不必解释概念，请生成三道练习',
    '不要重新出题，但请安排两道新的练习',
    '给三道练习并附答案',
    '能不能出三道练习题？',
    '可不可以给两道练习？',
    '请给出三道练习题并附答案',
])
def test_independent_affirmative_request_survives(question):
    assert exercise_request(question)
    assert not forbid_new_exercises(question)

def test_forbidden_generator_absent_and_existing_answer_published(monkeypatch):
    body='原题两点与函数不相容，应分别判断独立情境。'
    runner, provider, bus, _=setup(monkeypatch,'不必生成其他练习，只核对原题',
        [decision(body)],tool_result={'generated':True,'items':[]})
    run_turn(runner)
    assert bus.published[0]['content']==body
    assert len(provider.requests)==1
    assert provider.requests[0][1]['tools'] is None

def test_task_schema_rejects_term_and_version_without_rewriting_ids():
    async def handler(args):return args
    tool=ToolDefinition(name='course_relation_query',description='synthetic',handler=handler,
        parameters={'type':'object','properties':{'course_id':{'type':['string','null']},'direction':{'enum':['all','prerequisite','successor','related']}}})
    original=copy.deepcopy(tool.parameters)
    ctx={'course':{'id':'actual-A','name':'课程甲','term':'term-X','curriculum_course_id':'entity-Y'},'curriculum':{'version_code':'plan-Z'}}
    guarded=task_tools({tool.name:tool},'查询先修课程',ctx)[tool.name]
    for value in ['term-X','entity-Y','plan-Z','课程甲']:
        with pytest.raises(ValidationError):validate({'course_id':value},guarded.parameters)
    for args in [{},{'course_id':None},{'course_id':'actual-A'},{'course_id':'other-authorized-id'}]:validate(args,guarded.parameters)
    with pytest.raises(ValidationError):validate({'direction':'follow_up'},guarded.parameters)
    assert guarded.handler is handler and tool.parameters==original

@pytest.mark.parametrize('bad,good',[
    ('二项分布的提醒：p>0.5时Var(X)大于E(X)。','二项分布：E(X)=np，Var(X)=np(1-p)，0<p<1时方差小于期望。'),
    ('单位弹性处，小幅提价使收入不增不减。','单位弹性处收入一阶变化为零，不代表有限提价收入不变；需计算实际差值。'),
])
def test_specific_math_error_repaired_before_publication(monkeypatch,bad,good):
    runner,provider,bus,_=setup(monkeypatch,'检查这个解释是否成立',[decision(bad),decision(good)])
    result=run_turn(runner)
    assert result.update['delivery_repairs']==1
    assert len(provider.requests)==2
    assert bus.published[0]['content']==good

def test_math_persistent_error_still_bounded(monkeypatch):
    bad='二项分布：p>0.5时Var(X)大于E(X)。'
    runner,provider,bus,broker=setup(monkeypatch,'解释方差',[decision(bad)]*2)
    result=run_turn(runner)
    assert len(provider.requests)==2 and result.update['delivery_repairs']==1
    assert any(e['event_type']=='delivery_incomplete' for e in broker.events)

def test_point_substitution_wording_does_not_fake_progression():
    items=[{'question':'Q=100-2P，P=10时求点弹性？'},
           {'question':'给定P=15，计算Q=100-2P的点弹性。'},
           {'question':'求Q=100-2P在P=20处的点弹性。'}]
    assert repeated_operations(items)
    assert not repeated_operations([items[0],{'question':'比较点弹性与弧弹性的条件并解释差异。'}])

def test_short_answer_is_unchanged_without_tools_or_extra_model_calls(monkeypatch):
    body='导数表示函数在某一点的瞬时变化率。几何上，它是该点切线的斜率。'
    runner,provider,bus,_=setup(monkeypatch,'导数是什么？',[decision(body)])
    result=run_turn(runner)
    assert bus.published[0]['content']==body
    assert len(provider.requests)==1 and result.update['tool_call_counts']=={}

def test_full_requested_products_not_shortened(monkeypatch):
    runner,provider,bus,_=setup(monkeypatch,'请给三道练习和答案',[decision(PRODUCT)])
    run_turn(runner)
    assert bus.published[0]['content']==PRODUCT and '第3题' in bus.published[0]['content']
    assert len(provider.requests)==1

def test_correct_math_and_unrelated_variance_not_flagged():
    assert not semantic_gaps('二项分布方差不会大于期望。',[])
    assert not semantic_gaps('其他分布的方差大于期望。',[])
    assert not semantic_gaps('单位弹性处微分近似收入不变，不能说有限提价不变。',[])
    assert not semantic_gaps('负二项分布的方差大于期望。',[])
    assert not semantic_gaps('二项分布与负二项分布不同，后者的方差大于期望。',[])


def test_check_given_exercise_does_not_force_generation():
    assert not exercise_request('核对给定练习的答案，不修改原题条件')
    assert not exercise_request('请给出下面练习题的解答')
