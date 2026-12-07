"""Bounded evidence presentation and exact checks of explicit linear examples.

No retrieval, database access, general equation solving or semantic certification.
Unparsed math remains unknown. These checks never assign evaluation scores.
"""
from __future__ import annotations
import re
import ast
from fractions import Fraction
from typing import Any

SEMANTIC_INSTRUCTIONS = """## 证据语义与一致性
课程实体依据课程关系表中的实体类型及关系认定，不以是否有课程代码为判断条件。
id、curriculum_course_id 是内部实体标识；只有实际返回的 course_code 才是课程代码，未提供就说未提供。不要把实体ID冠以课程代码。
term 是开课学期；version_code 才是培养方案版本；source_version 是资料版本。字段缺失保持未知，不互相替代。
prerequisites 是先修课程，follow_ups 是后续课程；direction=prerequisite 时后续字段被省略，空数组不证明不存在后续或更多先修。条数受查询方向、权限及limit限制。
自动上下文中的 prerequisite knowledge/先修知识指知识点关系，不代表培养方案先修课。自动匹配为空不证明资料库为空。
没有本次可见课程关系证据时，不要先公开断言指定先修课名称；无工具权限就简短交接核验，不能把知识点名称填进课程名单。
来源属性必须按实际证据转述；没有真人审核证据不能声称经过教师审核。
练习默认各题独立，除非题干明确声明且参数确实一致。总结不能把不同资料中的观测点和函数合并成共用情境。
发布前核对题目参数是否满足所声明的函数，逐题答案与跨题假设分开核验。收入不等于利润，缺少成本不能推断利润最大化。
不要把一阶导数为零解释成有限价格变动后收入完全不变；区分微分近似与函数的实际差值。比较期望和方差时列公式及参数条件，不从某个参数阈值直接猜测大小关系。
用户提交的待核验题目中即使有冲突，也应指出冲突，不为凑成一致而改写原题条件。
区分已知条件、额外假设和推导结论。两个观测点只能确定割线斜率，不能据此认定整条曲线线性或两曲线平行；若假设线性须显式声明，不能当作题目已给条件。
只做可见结果检查，不输出内部思维链；无法核验的专业事实说明待专业人员复核。"""


def present_evidence(payload: dict[str, Any], tool_name: str) -> dict[str, Any]:
    """Add interpretation metadata beside unchanged tool results, not facts."""
    if tool_name != 'course_relation_query':
        return payload
    result = payload.get('result')
    if not isinstance(result, dict) or not result.get('ok'):
        return payload
    direction = result.get('direction')
    excluded = {'prerequisite':['follow_ups','knowledge_relations'],
                'successor':['prerequisites','knowledge_relations'],
                'related':['prerequisites','follow_ups']}.get(direction,[])
    return {**payload, 'interpretation': {
        'entity_type':'curriculum_course',
        'field_meanings': {'curriculum_course_id':'internal_entity_id_not_course_code',
            'course.term':'teaching_term_not_curriculum_version',
            'prerequisites':'prerequisite_courses','follow_ups':'successor_courses'},
        'excluded_by_direction':excluded,
        'missing_attributes':'Do not infer course_code or version_code when absent; no extra lookup was performed.',
        'scope':'Only this authorized query and limit; empty or excluded fields do not describe the entire database.'}}


NUMBER=r'[-+]?\d+(?:\.\d+)?'
FORMULA=re.compile(r'Q\s*=\s*('+NUMBER+r')\s*([+-])\s*(\d+(?:\.\d+)?)\s*\*?\s*P',re.I)


def _normalize(text: str) -> str:
    return text.replace('−','-').replace('－','-').replace('＝','=').replace('，',',')


def numeric_value(expression: str) -> Fraction | None:
    """Evaluate bounded arithmetic only; unknown expressions stay unknown."""
    expression = expression.strip().replace('×','*').replace('÷','/')
    if not expression or len(expression)>96 or not re.fullmatch(r'[\d\s.+*/()\-]+',expression):
        return None
    try:
        tree = ast.parse(expression, mode='eval')
        if sum(1 for _ in ast.walk(tree))>40:
            return None
        def visit(node):
            if isinstance(node,ast.Constant) and type(node.value) in {int,float}:
                return Fraction(str(node.value))
            if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
                value=visit(node.operand)
                return value if isinstance(node.op,ast.UAdd) else -value
            if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div)):
                a,b=visit(node.left),visit(node.right)
                if isinstance(node.op,ast.Add): return a+b
                if isinstance(node.op,ast.Sub): return a-b
                if isinstance(node.op,ast.Mult): return a*b
                return a/b
            raise ValueError('Unsupported arithmetic')
        return visit(tree.body)
    except (ValueError,TypeError,SyntaxError,ZeroDivisionError,OverflowError,RecursionError):
        return None


def _points(text: str):
    # Only explicit linked (P,Q) equalities or paired change descriptions.
    for m in re.finditer(r'P\s*=\s*('+NUMBER+r')\s*(?:[、,;；]|时)\s*Q\s*=\s*([^，,。；;\n]+)',text,re.I):
        # Consume the whole numeric equality chain, never its first number.
        rhs=re.match(r'[\d\s.+*/×÷()=\-]+',m[2])
        if not rhs or (rhs.end()<len(m[2]) and m[2][rhs.end()] not in '）)元件个单位$\\'):
            continue
        for expression in rhs[0].strip().rstrip('.').split('='):
            value=numeric_value(expression)
            if value is not None:
                yield Fraction(m[1]),value
    change=r'P\s*从\s*('+NUMBER+r')\s*(?:升|降|变)?(?:到|至)\s*('+NUMBER+r')\s*[、,;；]\s*Q\s*从\s*('+NUMBER+r')\s*(?:升|降|变)?(?:到|至)\s*('+NUMBER+r')'
    for m in re.finditer(change,text,re.I):
        yield Fraction(m[1]),Fraction(m[3])
        yield Fraction(m[2]),Fraction(m[4])


def linear_observation_conflicts(text: str) -> list[dict[str,str]]:
    """Check only literal Q=a±bP and explicit point pairs in the same scope.

    Never treats independent exercise observations as a shared function merely
    because another exercise contains that function. Not a general math parser.
    """
    text=_normalize(text)
    headings=r'(?m)^\s*(?:\*\*|#{1,4}\s*)?(?:第\s*[一二三四五六七八九十\d]+\s*题|(?:题目|练习|题)\s*[一二三四五六七八九十\d]+)'
    scopes=re.split(headings,text)
    # Whole-body sharing must be an affirmative claim in an introduction.
    intro=scopes[0] if len(scopes)>1 else ''
    shared=bool(re.search(r'(?:三题|两题|各题|所有题|全部题).{0,8}(?:共用|使用同一)|(?:共用同一|共用需求)',intro))
    shared_formula=FORMULA.search(intro) if shared else None
    conflicts=[]
    for scope in (scopes[1:] if len(scopes)>1 else [text]):
        formula=FORMULA.search(scope)
        if formula is None and shared_formula and not re.search(r'独立情境|另一情境|不同情境',scope):
            formula=shared_formula
        if formula is None:
            continue
        # Questions/quoted counterexamples need a human explanation; avoid
        # flagging a conflict that the visible answer explicitly rejects.
        if re.search(r'不满足|不相容|不成立|有冲突|矛盾|不能共用',scope):
            continue
        a=Fraction(formula[1]);b=Fraction(formula[3])*(1 if formula[2]=='+' else -1)
        for p,q in _points(scope):
            expected=a+b*p
            if q!=expected:
                conflicts.append({'kind':'linear_observation_conflict','formula':formula[0],
                    'p':str(p),'observed_q':str(q),'expected_q':str(expected)})
    return conflicts[:6]


def course_claim_gaps(question: str, text: str, results: list[dict[str,Any]]) -> list[str]:
    """Gate explicit recorded-prerequisite assertions, not generic study advice."""
    if not re.search(r'先修课|前置课',question):
        return []
    claims=[]
    for sentence in re.split(r'[。；;\n]',text):
        if re.search(r'撤回|更正|纠正|错误|误称|不能|不是|待核验|待查询|尚未|无法|没有依据|一般建议|建议准备|假设',sentence):
            continue
        if re.search(r'(?:先修|前置)课程?.{0,6}(?:未知|未确认)|(?:未知|未确认).{0,6}(?:先修|前置)课程?',sentence):
            continue
        if re.search(r'(?:先修|前置)课程?(?:名称|名单)?(?:有|为|是|包括|分别|[：:])|(?:属于|是).{0,8}(?:先修|前置)课程?',sentence):
            claims.append(sentence)
    if not claims:
        return []
    evidence=[r for r in results if r.get('ok') is True and r.get('direction') in {'all','prerequisite'} and isinstance(r.get('prerequisites'),list)]
    if not evidence:
        return ['发布前缺少本次成功的课程先修关系证据，不能公开已记录的课程名单；先真实查询，或保留未知并交接核验']
    names=[str(e.get('name') or '') for r in evidence for e in r['prerequisites'] if isinstance(e,dict)]
    for claim in claims:
        # A heading may introduce a list/table on subsequent lines.
        scope = text if re.search(r'[：:]\s*$',claim) else claim
        if not any(name and name in scope for name in names):
            return ['课程断言与本次先修课程实体名单不匹配；只使用实际课程关系中的名称，不把知识点充当课程']
        listed = re.split(r'(?:有|为|是|包括|分别|[：:])',claim,maxsplit=1)[-1]
        listed = re.split(r'正式|内部|课程代码|课程编码|学期|版本',listed,maxsplit=1)[0]
        emphasized = re.findall(r'\*\*([^*]+)\*\*',listed)
        if any(name.strip() not in names and not re.fullmatch(r'\d+门|[两三四五六七八九十]门',name.strip()) for name in emphasized):
            return ['课程名单含不在本次关系记录中的加粗名称；逐项核对课程实体，不把正确课程与知识点混列']
    return []


def reasoning_gaps(question: str, text: str) -> list[str]:
    """Narrow counterexample guard; no general semantic correctness claim."""
    if not re.search(r'两个.{0,5}(?:观测点|点)|两点|观测|P从',question):
        return []
    normalized_question = _normalize(question)
    supplied_formulas = {(Fraction(m[1]), Fraction(m[3])*(1 if m[2]=='+' else -1)) for m in FORMULA.finditer(normalized_question)}
    input_has_points = len(list(_points(normalized_question)))>=2
    explicit_linear_assumption = bool(re.search(r'(?:假设|已知|给定).{0,12}(?:A|甲|情境).{0,8}(?:线性|直线)',question))
    for sentence in re.split(r'[。；;\n]',text):
        conditional = bool(re.search(r'不能|无法|不足|不一定|未给|未必|不代表|不证明|假设|若|如果|只有|需先|不能据此',sentence))
        if re.search(r'平行.{0,14}(?:线|曲线)|两条.{0,6}直线|都是直线',sentence) and not conditional:
            return ['观测点只支持点值与割线比较，不能据此断言整条曲线线性或平行；撤回该推断，或明确标为额外线性假设下的条件结论']
        if input_has_points and supplied_formulas and not explicit_linear_assumption and not conditional:
            for formula in FORMULA.finditer(_normalize(sentence)):
                candidate=(Fraction(formula[1]), Fraction(formula[3])*(1 if formula[2]=='+' else -1))
                if candidate not in supplied_formulas:
                    return ['仅给观测点却引入了原题未给的完整线性需求函数；两点只能拟合一条直线，不能认定原曲线线性。删去该推断，或明确为额外线性假设下的示例']
    return []


def semantic_gaps(text: str, results: list[dict[str,Any]]) -> list[str]:
    gaps=[]
    for result in results:
        if result.get('direction') and isinstance(result.get('prerequisites'),list):
            entities=[result.get('course') or {},result.get('curriculum_course') or {},
                      *(result.get('prerequisites') or []),*(result.get('follow_ups') or [])]
            for entity in entities:
                internal=entity.get('curriculum_course_id') or entity.get('id')
                if internal and internal!=entity.get('course_code') and re.search(
                        r'课程(?:代码|编码|编号)\s*[：:为是]?\s*`?'+re.escape(str(internal)),text):
                    gaps.append('正文把内部实体标识称为课程代码；按实际字段说明代码未提供，课程实体仍由课程关系记录确认')
                    break
    for issue in linear_observation_conflicts(text):
        gaps.append(f"显式函数与观测点不相容：{issue['formula']} 在 P={issue['p']} 应为 Q={issue['expected_q']}，正文却写 Q={issue['observed_q']}；区分独立情境，不擅改原始条件")
    for paragraph in re.split(r'\n\s*\n', text):
        if (re.search(r'(?<!负)二项分布|B\s*\(\s*n\s*[,，]\s*p\s*\)', paragraph, re.I)
                and not re.search(r'负二项|其他分布|后者', paragraph)
                and re.search(r'(?:Var\s*\([^)]*\)|方差).{0,22}(?:大于|超过|>).{0,12}(?:E\s*\(|期望|均值)', paragraph, re.I)
                and not re.search(r'不(?:会|能|可能|是)|并非|错误|不成立|不大于|不超过', paragraph)):
            gaps.append('核对二项分布大小比较：对 n>0、0<p<1，E=np、Var=np(1-p)，故Var/E=1-p<1；不能声称p>0.5时方差超过期望。若谈其他分布须明确区分')
        if (re.search(r'单位弹性|弹性.{0,5}(?:为|等于|=)\s*1', paragraph)
                and re.search(r'提价|涨价|价格.{0,6}(?:升|增加)', paragraph)
                and re.search(r'收入.{0,12}(?:不变|不增不减)', paragraph)
                and not re.search(r'近似|一阶|微分|不意味着|不代表|不能|并非|不成立', paragraph)):
            gaps.append('区分单位弹性处的一阶变化与有限变动：对实际给定函数计算R(P+h)-R(P)，不能把导数为零直接说成提价后收入完全不变')
    return list(dict.fromkeys(gaps))[:6]
