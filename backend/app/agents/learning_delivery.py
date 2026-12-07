"""Conservative delivery guard, not an evaluator of professional correctness.

Only observable omissions trigger one repair in the discussion loop. These checks
never award scores, certify facts, or invent missing work from tool success.
"""
from __future__ import annotations

import json
import re
from typing import Any
from app.agents.evidence_semantics import SEMANTIC_INSTRUCTIONS, semantic_gaps, course_claim_gaps, reasoning_gaps

ARTIFACT_CHARS = 5000
TOOL_CHARS = 9000

DELIVERY_INSTRUCTIONS = """## 本轮学习产物交付
先完成用户点名的产物，再给必要解释；不复述分工和大段上下文缺失声明。
复习须有可执行要点与所要求的实际练习；练习默认附独立参考答案与必要步骤便于自查，用户明确只要题目/提示或不要答案时遵守限制。
“先查一下/接下来出题”只是意图；需要检索时现在调用工具，取得真实结果再回答。教学上下文未匹配不等于检索无资料。
需要依据资料出新题时使用 exercise_generate，不能跳过其资料约束自行无依据出题。
要求难度递增时传 progression=true：题间须增加运算/推理/迁移要求，不能仅换数或改难度标签；资料只支持某层次时说明局限。
题目称“依据资料生成的练习”；SYNTHETIC/合成来源仅是测试资料，approved 是技术状态，不代表真人审核或真实学校规定。
解释参数条件时区分充分条件与必要条件，不把题目恰好使用的数值范围说成结论成立的必要条件；新增检查题也须自查。
用户只要提示时只给方向与必要追问，不给最终数值、完整推导或新增带答案的检查题。
查询先修课程应使用课程关系工具，课程名称与知识点名称分开；知识点关系不能充当培养方案的课程关系。
来源无命中、权限受限或工具失败须如实说明；遵守现有无资料不得出题的限制。不臆测学生学情。
有证据的纠错须替换较早错误结论，明确更正内容；有人纠正不等于原先一致。事实不足保留未知。
只按用户要求组织正文，无须统一模板。结束前检查产物是否真的可见，不把工具成功当成交付。"""
DELIVERY_INSTRUCTIONS += '\n出题内部逐题组织题干、给定条件、明确所求、答案和解析。先写学生要完成的任务，再写解答；只有题号、主题、公式或解答不算题干。不要向用户展示内部检查过程。'


SYNTHESIS_INSTRUCTIONS = """先核对后出现的纠正及其引用依据，不能按最早发言或人数决定结论。
区分课程与知识点；有证据纠错时在最终结论替换错误名称并明确撤回原说法。
分歧依据发言实质判断，不能只看 CHALLENGE 标签；仅实际存在相互矛盾的公开说法时说明分歧。此前只是待核验、后来证据补齐时称为证据更新，不虚构争议。已公开错误须点明撤回什么及替换结论，未解决则保留。
题干、答案、推导等核心产物不能被摘要代替；用户只要提示时不得补出答案。
合成资料明确为测试设定，技术 approved 不代表真人审核；资料生成的新题不称为课件原题。
只使用给出的发言及其可见证据，不能引入新事实；证据不足明确未知。优先结论和产物，按需交代依据与分歧，无须四段模板。"""

DELIVERY_INSTRUCTIONS += '\n' + SEMANTIC_INSTRUCTIONS
SYNTHESIS_INSTRUCTIONS += '\n' + SEMANTIC_INSTRUCTIONS


def artifact_request(question: str) -> bool:
    return bool(re.search(r'复习|出题|练习|测验|逐步|推导|步骤', question))


def hint_only(question: str) -> bool:
    return bool(re.search(r'只(?:要|给|需).{0,6}提示|先.{0,4}提示', question))


def course_prerequisite_request(question: str) -> bool:
    return bool(re.search(r'先修课程|先修课|前置课程|前置课', question))


def exercise_request(question: str) -> bool:
    # A request to check existing work is not permission to generate new work.
    # Remove only explicit negated clauses, retaining a separate affirmative
    # request such as “不要给答案，但请出两道练习题”.
    if hint_only(question):
        return False
    request = re.sub(r'能不能|可不可以', '可以', question)
    clauses = re.split(r'[，,。；;！？\n]|但是|但|不过|而是', request)
    return any(_generation_clause(clause) and not _negated_generation(clause) for clause in clauses)


def _generation_clause(clause: str) -> bool:
    return bool(re.search(r'(?<!给)出.{0,12}(?:题|练习)|给出\s*[一二三四五六七八九十\d]+\s*(?:道|个|组).{0,8}(?:题|练习)|(?:生成|安排|给(?!定|出)|提供).{0,10}(?:练习|测验)', clause))


def _negated_generation(clause: str) -> bool:
    return bool(re.search(r'(?:暂不|先不|不要|无需|不必|不再|别|勿|不需要|不希望|不用|不)[^，,。；;！？\n]{0,12}(?:出.{0,8}题|(?:生成|安排|提供|给).{0,10}(?:练习|题目|题|测验))', clause))


def forbid_new_exercises(question: str) -> bool:
    return hint_only(question) or (not exercise_request(question) and any(
        _negated_generation(c) for c in re.split(r'[，,。；;！？\n]|但是|但|不过|而是', question)))


def render_materials(results: list[dict[str, Any]], question: str) -> str:
    """A budget fallback can publish actual generated items without another model.

    No new questions, answers, difficulty or source claims are invented here.
    """
    items = [item for result in results if result.get('generated') for item in result.get('items') or []]
    if not items:
        return ''
    answers = not hint_only(question) and not re.search(r'不要.{0,5}(?:答案|解答)|只(?:要|给).{0,5}题目|不含答案', question)
    lines = ['以下为工具依据资料生成的练习。合成来源仅用于测试，技术 approved 不代表真人审核。']
    for index, item in enumerate(items[:5], 1):
        lines.append(f'第{index}题：{item.get("question") or "（题干缺失）"}')
        if answers:
            lines.append('答案：' + str(item.get('answer') or '工具未提供，未交付答案'))
            if item.get('steps'):
                lines.append('步骤：' + '；'.join(str(s) for s in item['steps']))
        sources = item.get('sources') or []
        lines.append('依据：' + '；'.join(str(s.get('title') or s.get('source_id') or '来源属性缺失') for s in sources))
    if re.search(r'递增|递进', question) and repeated_operations(items):
        lines.append('未完成项：工具题目存在同法重复，不能确认难度递进。')
    return '\n\n'.join(lines)


def all_exercise_blocks(text: str) -> list[str]:
    # A heading alone is not an exercise. Require visible question material.
    explicit = r'(?m)^\s*(?:\*\*|#{1,4}\s*)?(?:第\s*[一二三四五六七八九十\d]+\s*题|(?:题目|练习|题)\s*[一二三四五六七八九十\d]+)'
    # If exercises have explicit headings, numbered solution steps belong inside
    # them. Splitting those steps generated false missing-answer repairs.
    pattern = explicit if re.search(explicit, text) else r'(?m)^\s*\d+[.、]\s*'
    parts = re.split(pattern, text)
    return parts[1:]


def has_exercise_stem(block: str) -> bool:
    # Solution verbs cannot supply a missing request in the exercise itself.
    stem = re.split(r'(?:\*\*|#{1,4}\s*)?(?:参考答案|答案|解析|解答|解题步骤|步骤)\s*[：:（(\n]|(?:\*\*)?(?:参考答案|解析|解答)(?:\*\*)', block, maxsplit=1)[0]
    stem = re.sub(r'^\s*[（(][^）)\n]*[）)]\*{0,2}', '', stem.lstrip('*：: '))
    return bool(stem.strip() and re.search(r'[？?]|(?<![需所])求(?!解步骤)|计算|判断|证明|说明|写出|解释|比较|分析|任务\s*[：:]',stem))


def exercise_blocks(text: str) -> list[str]:
    return [block for block in all_exercise_blocks(text) if has_exercise_stem(block)]


def repeated_operations(items: list[dict[str, Any]]) -> bool:
    """Only detect literal same-operation variants, not certify progression.

    Labels and numeric substitutions don't establish different reasoning. Other
    semantic progression remains a manual review, not a keyword score.
    """
    signatures = []
    questions = [str(item.get('question') or '') for item in items]
    if len(questions) > 1 and all(re.search(r'点弹性', q) and not re.search(
            r'反推|反求|求出价格|求价格|比较|判断|证明|推导|解释|收入|利润|条件|是否|为什么|为何', q) for q in questions):
        return True
    for item in items:
        question = str(item.get('question') or '')
        if not question:
            return False
        normalized = re.sub(r'基础|进阶|提高|高级|第[一二三\d]+题', '', question)
        normalized = re.sub(r'\d+(?:\.\d+)?', '#', normalized)
        normalized = re.sub(r'[\s，,。；;：:（）()*]', '', normalized)
        signatures.append(normalized)
    return len(signatures) > 1 and len(set(signatures)) < len(signatures)


def delivery_gaps(question: str, text: str, results: list[dict[str, Any]]) -> list[str]:
    """Return concrete conservative gaps; unknown professional truth isn't a gap."""
    gaps = semantic_gaps(text, results)
    gaps.extend(course_claim_gaps(question,text,results))
    gaps.extend(reasoning_gaps(question,text))
    blocks = exercise_blocks(text)
    if hint_only(question):
        if re.search(r'(?:答案|结果)\s*[：:=]\s*[-+\d]|最终.{0,8}[=＝]\s*\d', text):
            gaps.append('用户仅要提示，正文泄露最终答案；改为提示并去掉答案')
        return gaps
    if forbid_new_exercises(question) and re.search(
            r'(?:自查|检查点|练一练|边界问题).{0,12}[：:]?.{0,160}(?:如果|若把|试着|请计算|会.*[？?])',text):
        gaps.append('用户禁止生成额外练习，正文仍新增自查题或检查点；删去新增问题，仅核验用户原题')
    if (not blocks
            and re.search(r'(?:先|接下来|稍后|将).{0,18}(?:检索|查询|查一下|查一|出题|生成练习)', text)
            and not re.search(r'无权|权限不足|没有找到|无相关资料|调用失败|检索失败', text)):
        gaps.append('正文仅承诺下一步，没有可见学习产物；需要工具则真实执行后再交付')
    requested_count = re.search(r'([一二三四五六七八九十\d]+)\s*(?:道|个)\s*(?:\S{0,10})?(?:题|练习)', question)
    count = None
    if requested_count:
        raw = requested_count.group(1)
        count = int(raw) if raw.isdigit() else dict(zip('一二三四五六七八九十', range(1, 11))).get(raw)
    if exercise_request(question):
        raw_blocks = all_exercise_blocks(text)
        for index, block in enumerate(raw_blocks,1):
            if not has_exercise_stem(block):
                gaps.append(f'第{index}题未交付明确题干：必须在答案之前写出条件和所求；只修复该题，保留其他已完整题目')
        if count and raw_blocks and len(raw_blocks)<count:
            gaps.append(f'用户要求{count}道题，正文仅有{len(raw_blocks)}道；补齐缺失题目，保留已完整题目')
    grounded_items = []
    for result in results:
        if result.get('generated'):
            grounded_items.extend(result.get('items') or [])
    # Tool-generated materials are evidence of feasibility, never a delivered answer.
    if grounded_items and artifact_request(question):
        required = count or len(grounded_items)
        if len(blocks) < required:
            gaps.append(f'工具已生成教学材料，但正文未展示对应的 {required} 道实际题干')
        if re.search(r'递增|递进', question) and repeated_operations(grounded_items):
            gaps.append('工具题干存在仅换数字的同法重复，须在资料范围内改变推理任务；无法做到则说明局限')
    if (blocks and re.search(r'练习|出题|测验', question)
            and not re.search(r'不要.{0,5}(?:答案|解答)|只(?:要|给).{0,5}题目|不含答案', question)
            and any(not re.search(r'答案|解析|解答', block) for block in blocks)):
        gaps.append('正文中部分题目缺少对应答案或解析；在正文中逐题给出参考答案供自查')
    return gaps


def tool_message(payload: dict[str, Any]) -> str:
    """Keep structured evidence and all small item arrays, never slice JSON."""
    raw = json.dumps(payload, ensure_ascii=False)
    if len(raw) <= TOOL_CHARS:
        return raw

    def compact(value, limit):
        if isinstance(value, str) and len(value) > limit:
            return value[:limit] + '…[字段截断，未展示部分不能作为已知事实]'
        if isinstance(value, dict):
            return {k: compact(v, limit) for k, v in value.items()}
        if isinstance(value, list):
            return [compact(v, limit) for v in value]
        return value

    for limit in (700, 350, 160):
        reduced = {**compact(payload, limit), 'truncated': True}
        raw = json.dumps(reduced, ensure_ascii=False)
        if len(raw) <= TOOL_CHARS:
            return raw
    return json.dumps({'ok': payload.get('ok'), 'truncated': True,
                       'evidence_unavailable_in_context': True,
                       'message': '结果超出上下文上限，不能声称已读取完整资料或题目；缩小查询后再核验。'}, ensure_ascii=False)
