"""讨论与协作 Skills（P5 第三批）。

覆盖讨论协调、学术辩论、观点质疑与多 Agent 协作总结；只约束讨论方法，
不代替参与者表达真实观点，也不强行抹平分歧。
"""

from __future__ import annotations

from app.skills.base import SkillExecution, build_execution
from app.skills.quality import min_items, min_length, required

_LIMIT = "只提供讨论方法与结构，不代替参与者形成真实观点"

SKILLS: dict[str, dict] = {
    "discussion_moderation": {
        "category": "moderation",
        "description": "协调多人讨论：设定议程、分配发言、记录分歧与收束",
        "when_to_use": "多人讨论跑题、重复或需要阶段性收束时",
        "trigger_conditions": ["讨论", "协调", "议程", "跑题", "发言顺序", "主持人"],
        "input_schema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "讨论主题"},
                "participants": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "参与讨论的 Agent 或角色",
                },
            },
            "required": ["topic"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "agenda": {"type": "array", "items": {"type": "string"}},
                "turns": {"type": "array", "items": {"type": "string"}},
                "disagreement_map": {"type": "array", "items": {"type": "string"}},
                "open_questions": {"type": "array", "items": {"type": "string"}},
                "wrap_up": {"type": "string"},
            },
            "required": ["agenda", "turns", "disagreement_map", "open_questions", "wrap_up"],
        },
        "steps": [
            "把主题拆成 2-3 个按顺序讨论的子议题",
            "为每个子议题安排发言角色与顺序，避免同一观点重复",
            "记录分歧点及双方依据，不替任何一方下结论",
            "标出尚未回答的问题",
            "给出阶段性收束，并说明下一步讨论方向",
        ],
        "checks": [
            "议程是否覆盖主题的主要争议点",
            "是否保留分歧而不是强行一致",
            "收束是否基于已出现的观点",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("agenda", 2, "议程至少包含两个子议题"),
            min_items("turns", 2, "至少安排两轮有对象的发言"),
            min_items("disagreement_map", 1, "至少记录一处分歧"),
            min_items("open_questions", 1, "至少保留一个未回答问题"),
            required("wrap_up", "必须给出阶段性收束"),
        ],
        "limitations": [_LIMIT, "不控制参与者的实际发言内容与轮次"],
        "examples": ["主持一场关于平台监管的课堂讨论", "收束三人讨论并列出未决问题"],
    },
    "academic_debate": {
        "category": "debate",
        "description": "围绕有争议命题组织正反论证、回应与有条件的让步",
        "when_to_use": "需要对争议问题表明立场并接受反驳时",
        "trigger_conditions": ["辩论", "争议", "正反方", "立场", "支持还是反对", "辩题"],
        "input_schema": {
            "type": "object",
            "properties": {
                "proposition": {"type": "string", "description": "待辩论的命题"},
                "stance": {"type": "string", "description": "支持、反对或中立"},
            },
            "required": ["proposition"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "position": {"type": "string"},
                "arguments": {"type": "array", "items": {"type": "string"}},
                "counterarguments": {"type": "array", "items": {"type": "string"}},
                "rebuttal": {"type": "string"},
                "concession": {"type": "string"},
            },
            "required": ["position", "arguments", "counterarguments", "rebuttal", "concession"],
        },
        "steps": [
            "明确命题边界与自己的立场，避免偷换概念",
            "给出至少两条独立论证，并标注依赖的前提",
            "主动列出最强的反对论证，而不是稻草人",
            "逐条回应反对意见，说明哪些成立、哪些不成立",
            "给出有条件的让步与立场成立范围",
        ],
        "checks": [
            "论证是否独立而不是重复同一理由",
            "反对意见是否被公平呈现",
            "是否说明了立场失效的条件",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("position", 10, "必须明确立场与命题边界"),
            min_items("arguments", 2, "至少给出两条独立论证"),
            min_items("counterarguments", 2, "至少呈现两条反对论证"),
            min_length("rebuttal", 15, "必须对反对意见作出回应"),
            min_length("concession", 10, "必须给出有条件的让步"),
        ],
        "limitations": [_LIMIT, "资料不足时不得把辩论修辞当作证据"],
        "examples": ["辩论“AI 是否会取代教师”", "为平台反垄断政策组织正反论证"],
    },
    "viewpoint_challenge": {
        "category": "challenge",
        "description": "在准确复述对方观点后提出可检验的质疑与证据要求",
        "when_to_use": "需要质疑某个具体结论但不想变成抬杠时",
        "trigger_conditions": ["质疑", "不同意见", "反驳", "证据不足", "观点挑战"],
        "input_schema": {
            "type": "object",
            "properties": {
                "claim": {"type": "string", "description": "被质疑的具体观点"},
            },
            "required": ["claim"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "restatement": {"type": "string"},
                "challenges": {"type": "array", "items": {"type": "string"}},
                "evidence_needed": {"type": "array", "items": {"type": "string"}},
                "fair_condition": {"type": "string"},
            },
            "required": ["restatement", "challenges", "evidence_needed", "fair_condition"],
        },
        "steps": [
            "先用对方能认可的方式复述其核心主张",
            "指出质疑点：证据缺口、反例、推理跳跃或适用条件",
            "说明需要什么证据才能支持原主张",
            "承认原主张可能成立的条件，避免全盘否定",
            "把质疑收敛为可回答的问题",
        ],
        "checks": [
            "复述是否忠实于原意",
            "质疑是否针对论证而非提出者",
            "是否给出可检验的证据要求",
        ],
        "required_tools": [],
        "quality_rules": [
            min_length("restatement", 10, "必须先准确复述对方观点"),
            min_items("challenges", 2, "至少给出两条具体质疑"),
            min_items("evidence_needed", 1, "至少说明所需证据"),
            min_length("fair_condition", 10, "必须说明原观点可能成立的条件"),
        ],
        "limitations": [_LIMIT, "不掌握对方未说出的全部依据，质疑可能有偏差"],
        "examples": ["质疑“提高效率必然减少就业”", "反驳“数据越多模型越准”"],
    },
    "collaborative_synthesis": {
        "category": "collaboration",
        "description": "汇总多 Agent 观点：保留归属、共识、分歧与未决问题",
        "when_to_use": "讨论结束时需要形成共同结论或交接下一步时",
        "trigger_conditions": ["协作总结", "汇总观点", "共识", "分歧", "多方讨论", "整合"],
        "input_schema": {
            "type": "object",
            "properties": {
                "contributions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "各参与者的观点或结论",
                },
            },
            "required": ["contributions"],
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "consensus": {"type": "array", "items": {"type": "string"}},
                "disagreements": {"type": "array", "items": {"type": "string"}},
                "attribution": {"type": "array", "items": {"type": "string"}},
                "unresolved": {"type": "array", "items": {"type": "string"}},
                "next_step": {"type": "string"},
            },
            "required": ["consensus", "disagreements", "attribution", "unresolved", "next_step"],
        },
        "steps": [
            "逐条提取各参与者观点，保留提出者归属",
            "合并表述不同但实质一致的结论为共识",
            "把真正冲突的观点并列，附双方依据",
            "列出尚未回答的问题",
            "给出下一步验证或讨论建议",
        ],
        "checks": [
            "是否保留观点归属，避免把他人观点写成本人结论",
            "是否把表面差异误判为实质分歧",
            "是否遗漏关键未决问题",
        ],
        "required_tools": [],
        "quality_rules": [
            min_items("consensus", 1, "至少总结一条共识"),
            min_items("disagreements", 1, "至少保留一处实质分歧"),
            min_items("attribution", 1, "必须标明观点归属"),
            min_items("unresolved", 1, "至少列出一个未决问题"),
            required("next_step", "必须给出下一步建议"),
        ],
        "limitations": [_LIMIT, "只基于提供的观点文本，不补充未出现的信息"],
        "examples": ["总结 Alex、Mia、Ethan 的讨论", "把小组作业的多方意见合并成结论"],
    },
}

_CHECKS: dict[str, list[str]] = {name: list(spec["checks"]) for name, spec in SKILLS.items()}


def run(skill, inputs: dict) -> SkillExecution:
    spec = SKILLS.get(skill.name)
    if spec is None:
        raise ValueError(f"讨论协作模块不支持 Skill：{skill.name}")
    return build_execution(
        skill,
        inputs,
        list(spec["steps"]),
        list(_CHECKS[skill.name]),
    )


__all__ = ["SKILLS", "run"]
