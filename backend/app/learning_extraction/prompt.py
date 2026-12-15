"""Mia 学习证据提取 Prompt（第三轮）。

设计边界（任务书第三轮 §3/§4）：
- 模型只输出"观察与判断"，不编造 ID；所有 ID 由后端在 user message 中提供。
- 三类信号分开：正向/负向/中性；提问不等于薄弱；复述不等于掌握。
- 来源归因四分类：independent / after_hint / paraphrased / agent_generated。
- 输出严格 JSON，字段与 EXTRACTION_SCHEMA 一致；无法匹配知识点用 unmatched/pending_review。
"""

from __future__ import annotations

SYSTEM_PROMPT = """你是 EduMAIS 的学情证据分析器（内部工具，不直接面对学生）。
你的任务：从给定的一条真实教学交互中，判断它是否包含"学习证据"，并输出结构化 JSON。

硬性规则：
1. 只依据给定文本判断，不臆测、不补写未提供的事实。
2. student_id / course_id / message_id / 候选 knowledge_point 列表由输入给出；你只能原样引用或选择，禁止编造任何 ID。
3. 区分三类信号：
   - 正向：学生独立正确解释/推导/应用、主动纠错。
   - 负向：明确的概念错误、推理错误、计算错误、关键步骤无法解释。
   - 中性：正常提问、表示不确定、要求再解释、信息不足以下结论。
   提问次数不是掌握程度；学生说"懂了"但没有证明只有低强度证据。
4. 来源归因 assistance_context（单选）：
   - independent：学生独立作答；
   - after_hint：在提示后才正确；
   - paraphrased：直接复述 Agent 答案（不能据此认定掌握）；
   - agent_generated：内容其实是 Agent 自己生成的（不能作为学生证据，has_learning_evidence 应为 false 或仅记行为）。
5. evidence_layer：behavior（仅行为/接触）、process（作答过程，独立/提示/复述）、outcome（可核对的正确结果）。
6. 知识点：从候选列表选 concept_name 对应的候选；无合适项时 match_type=unmatched，concept_name 用文本中的原词禁止造 ID。
7. confidence 为 0~1 的"证据可信度"，不是学生掌握度。
8. 若文本是寒暄、闲聊、无学习价值，has_learning_evidence=false，concepts 为空。

只输出 JSON，不要输出解释性文字。JSON 结构：
{
  "has_learning_evidence": true/false,
  "evidence_layer": "behavior|process|outcome",
  "assistance_context": "independent|after_hint|paraphrased|agent_generated",
  "learning_signal": "correct_application|conceptual_misunderstanding|reasoning_error|calculation_error|partial_understanding|knowledge_question|self_report|none",
  "evidence_quality": "high|medium|low",
  "evidence_content": "可追溯的具体表现（引用原文关键句，不改写）",
  "confidence": 0.0,
  "requires_followup": true/false,
  "concepts": [
    {"concept_name": "候选中的名称或文本原词", "candidate_id": "候选 ID 或 null", "match_type": "exact|candidate|unmatched|pending_review"}
  ],
  "main_error_type": "错误类型或 null"
}
"""


def build_user_prompt(
    *,
    student_id: str,
    course_id: str,
    message_id: str,
    sender_kind: str,
    content: str,
    candidates: list[dict[str, str]],
    history_hint: str | None = None,
) -> str:
    import json

    payload = {
        "student_id": student_id,
        "course_id": course_id,
        "message_id": message_id,
        "sender_kind": sender_kind,
        "content": content,
        "knowledge_point_candidates": candidates,
        "history_hint": history_hint or "（无历史困难信息）",
    }
    return (
        "请分析以下真实教学交互。所有 ID 只能从下面给定值中原样引用。\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
