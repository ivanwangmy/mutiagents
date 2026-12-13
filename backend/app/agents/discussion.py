from __future__ import annotations

import json
import hashlib
import operator
import re
import time
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.agents.config import AgentProfile
from app.agents.evidence_semantics import present_evidence
from app.agents.response_policy import response_guidance, task_tools
from app.agents.concise_policy import use_concise_mode
from app.agents.adaptive_routing import route_task, preferred_responder, routing_guidance
from app.agents.registry import registry
from app.agents.learning_delivery import (
    ARTIFACT_CHARS, DELIVERY_INSTRUCTIONS, SYNTHESIS_INSTRUCTIONS,
    artifact_request, course_prerequisite_request, delivery_gaps, exercise_blocks, exercise_request, forbid_new_exercises,
    render_materials, tool_message,
)
from app.core.budget import needs_wrap_up, plan_model_call
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.events import event_broker
from app.memory.experience import experience_manager
from app.memory.manager import memory_manager
from app.memory.runtime import memory_runtime
from app.memory.student import student_memory_manager
from app.messaging.bus import message_bus
from app.model.base import ModelError, ToolCallRequest
from app.model.registry import model_registry
from app.models import Conversation, TaskEvent, TaskExecution, User
from app.security.roles import STUDENT
from app.services.citation import verify_citation
from app.services.quality_checker import run_quality_checks
from app.services.teaching_context import TeachingContext, render_for_agent
from app.skills.registry import skills_registry
from app.tools.base import ToolContext, ToolResult
from app.tools.executor import tool_executor
from app.tools.permissions import tool_permission_manager
from app.utils.tokens import estimate_messages_tokens, estimate_tokens

logger = get_logger(__name__)

ACTIONS = {
    "RESPOND",
    "ASK_USER",
    "MESSAGE_AGENT",
    "REQUEST_HELP",
    "CHALLENGE",
    "USE_TOOL",
    "WAIT",
    "FINISH",
}
DIRECTED_ACTIONS = {"MESSAGE_AGENT", "REQUEST_HELP", "CHALLENGE", "HANDOFF"}
SPEAKING_ACTIONS = {"RESPOND", "MESSAGE_AGENT", "REQUEST_HELP", "CHALLENGE", "HANDOFF"}

MAX_CONTENT_CHARS = 1600
MAX_TRANSCRIPT_MESSAGES = 8
MAX_NATIVE_TOOL_ROUNDS = 4

PROTOCOL = """## 多人课堂协作协议
你是本次课堂的参与者之一，参与者只有：{participants}。
你不能假设存在其他 Agent，也不能代替别人发言。
你必须根据当前讨论内容自主决定本轮行为，不存在固定发言顺序。

可选 action：
- RESPOND：直接回应用户或补充观点。
- ASK_USER：向用户提出一个明确问题。
- MESSAGE_AGENT：向另一位参与者发送消息。
- REQUEST_HELP：请另一位参与者补充或协助。
- CHALLENGE：指出另一位参与者观点中的具体分歧并说明理由。
- USE_TOOL：调用工具获取真实结果；只允许下列工具：{tools}
- WAIT：本轮没有新增价值，不发言。
- FINISH：认为讨论已经充分，结束自己的参与。

输出要求：只输出一个 JSON 对象，不要 markdown 代码块，不要额外解释：
{{"action":"RESPOND","receiver":null,"content":"你的发言正文","reason":"一句话说明为何这样选择","tool":null,"reply_to":null,"next_speaker":null}}

规则：
1. 需要发言时必须给出实质内容，并尽量引用记录中的具体观点，不要泛泛而谈。
2. 没有新增价值时用 WAIT；讨论已充分时用 FINISH。不要为了发言而发言。
2.1 质疑某个具体观点时用 CHALLENGE 并填写 receiver；向具体参与者提问用 QUESTION；
    需要他人能力协助时用 REQUEST_HELP。不要把所有发言都标成 RESPOND。
3. MESSAGE_AGENT / REQUEST_HELP / CHALLENGE 必须填写 receiver，且 receiver 必须是参与者。
4. USE_TOOL 时 tool 填写 {{"name":"工具名","arguments":{{...}}}}，content 可以为空。
5. reply_to 填写你要回应的消息编号（如 m3），没有就填 null。
6. next_speaker 可填写你认为最适合接话的参与者 id；没有明确判断时填 null，由调度器按参与度选择。不要机械轮流。
7. 保持你固定的人格与身份，不要冒充其他参与者。
8. 需要工具时优先直接发起原生工具调用，可在一轮内调用多个互不依赖的工具；
   只有在原生工具不可用的兼容模式下，才用 USE_TOOL JSON。工具返回结果后再给出发言。
9. 分工优先于轮流出场：先看「当前分工」与「尚未解决的分歧」，只补充他人未覆盖的部分；
   不要重复已经充分表达的结论。没有新增价值就用 WAIT 或 FINISH。
10. 你是第 2 位及以后发言者时，先用一句话点明你回应谁、哪一点，再给出新信息或明确的反对理由。
11. 质疑就是分歧归属：用 CHALLENGE 时必须填写 receiver；被质疑者回应时，应把 reply_to
    指向该质疑的编号（如 m3），系统会据此标记分歧是否已被回应。
12. 讨论进入多轮后，擅长归纳的参与者应主动收束：分别列出「已达成共识 / 仍有分歧 /
    待解决问题」，并保留观点归属；不要为了和气而抹平分歧。
13. 若问题超出你的能力画像边界，不要硬答：说明限制，并用 REQUEST_HELP 请求最合适的参与者。"""


class DiscussionState(TypedDict, total=False):
    delivery_repairs: int
    publication_evidence: list[dict[str, Any]]
    question: str
    messages: Annotated[list[dict[str, Any]], operator.add]
    actions: Annotated[list[dict[str, Any]], operator.add]
    turn: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
    sent_count: int
    spoken_counts: dict[str, int]
    finished_agents: list[str]
    # 计划内主动 WAIT 的 Agent：不再重复调度，但不算 FINISH。
    passed_agents: list[str]
    tool_call_counts: dict[str, int]
    tool_success_counts: dict[str, int]
    consecutive_waits: int
    open_disputes: list[dict[str, Any]]
    resolved_disputes: int
    active_agent: str
    stop_reason: str
    started_at: float
    quality_report: dict[str, Any]
    finalized: bool


@dataclass(slots=True)
class DiscussionResult:
    turns: int
    sent_messages: int
    model_calls: int
    prompt_tokens: int
    completion_tokens: int
    stop_reason: str
    actions: list[dict[str, Any]] = field(default_factory=list)
    open_disputes: int = 0
    resolved_disputes: int = 0
    quality_report: dict[str, Any] = field(default_factory=dict)


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _salvage_content(text: str) -> str | None:
    """JSON 被 max_tokens 截断时，尽量取出 content 字段的真实正文。"""
    match = re.search(r'"content"\s*:\s*"', text)
    if match is None:
        return None
    rest = text[match.end() :]
    chars: list[str] = []
    escaped = False
    for char in rest:
        if escaped:
            chars.append(char)
            escaped = False
            continue
        if char == "\\":
            escaped = True
            chars.append(char)
            continue
        if char == '"':
            break
        chars.append(char)
    raw = "".join(chars).rstrip(' ,}')
    try:
        return json.loads(f'"{raw}"').strip() or None
    except json.JSONDecodeError:
        return raw.replace("\\n", "\n").replace('\\"', '"').strip() or None


def parse_decision(
    text: str, agent_id: str, participants: list[str], *, content_limit: int = MAX_CONTENT_CHARS
) -> dict[str, Any]:
    """解析 Agent 的结构化决策；解析失败时回退为真实文本发言，绝不编造。"""
    raw = _extract_json(text)
    fallback = raw is None
    data = raw or {}
    action = str(data.get("action", "")).strip().upper()
    if action == "SPEAK":
        action = "RESPOND"
    if action == "MESSAGE":
        action = "MESSAGE_AGENT"
    if action not in ACTIONS:
        action = "RESPOND" if text.strip() else "WAIT"

    content = str(data.get("content") or "").strip()[:content_limit]
    if not content and fallback and text.strip():
        content = (_salvage_content(text) or text.strip())[:content_limit]

    receiver = data.get("receiver")
    receiver = receiver.strip().lower() if isinstance(receiver, str) else None
    if action in DIRECTED_ACTIONS:
        if receiver not in participants or receiver == agent_id:
            action = "RESPOND"
            receiver = None
    else:
        # 只有定向动作才允许 receiver，避免 RESPOND 携带残留接收者
        receiver = None

    if action in SPEAKING_ACTIONS and not content:
        action = "WAIT"

    tool = data.get("tool")
    if action == "USE_TOOL":
        if not isinstance(tool, dict) or not tool.get("name"):
            action = "RESPOND" if content else "WAIT"
        elif not isinstance(tool.get("arguments"), dict):
            tool = {"name": tool["name"], "arguments": {}}
    else:
        tool = None

    reply_to = data.get("reply_to")
    reply_to = reply_to.strip() if isinstance(reply_to, str) else None

    next_speaker = data.get("next_speaker")
    next_speaker = next_speaker.strip().lower() if isinstance(next_speaker, str) else None
    if next_speaker not in participants or next_speaker == agent_id:
        next_speaker = None

    return {
        "action": action,
        "receiver": receiver,
        "content": content,
        "reason": str(data.get("reason") or "")[:200],
        "tool": tool,
        "reply_to": reply_to,
        "next_speaker": next_speaker,
        "fallback": fallback,
    }


def pick_opening(participants: list[str], question: str) -> str:
    """根据问题类型选择首位发言者；不是固定轮流。"""
    text = question.lower()
    scores = {"alex": 0, "mia": 0, "ethan": 0}
    if any(k in text for k in ("定义", "概念", "原理", "机制", "为什么", "理论", "分析", "区别")):
        scores["alex"] += 3
    if any(k in text for k in ("不懂", "不会", "怎么学", "步骤", "总结", "整理", "帮我", "基础", "通俗")):
        scores["mia"] += 3
    if any(k in text for k in ("质疑", "反例", "真的", "是否", "问题", "追问", "缺点", "局限")):
        scores["ethan"] += 3
    order = {agent_id: index for index, agent_id in enumerate(participants)}
    return max(participants, key=lambda item: (scores.get(item, 0), -order[item]))


class DiscussionRunner:
    """Discussion Manager + LangGraph 动态调度。

    管理器只负责预算、参与者与路由，不生成任何 Agent 发言内容。
    """

    def __init__(
        self,
        *,
        conversation_id: str,
        task_id: str,
        question: str,
        participants: list[str],
        classroom_context_block: str | None = None,
        classroom_available_pages: set[int] | None = None,
        teaching_plan: dict[str, Any] | None = None,
        teaching_context: dict[str, Any] | None = None,
    ) -> None:
        self.conversation_id = conversation_id
        self.task_id = task_id
        self.question = question
        # 课堂上下文：注入每个 Agent 的提问消息，并作为引用校验的白名单。
        # 为 None 表示非课堂会话，不注入也不做引用门控。
        self.classroom_context_block = classroom_context_block
        self.classroom_available_pages: set[int] | None = (
            set(classroom_available_pages) if classroom_available_pages is not None else None
        )
        # 只有被选中的参与者才进入调度；去重与未知 Agent 在此统一拦截
        self.participants = registry.validate_participants(participants)
        if len(self.participants) != len(participants):
            logger.warning("参与者去重：%s -> %s", participants, self.participants)
        self._names = {
            agent_id: registry.get(agent_id).name for agent_id in self.participants
        }
        self._tool_max_calls = {
            agent_id: tool_permission_manager.max_calls_for(registry.get(agent_id))
            for agent_id in self.participants
        }
        # 教学计划：只读取后端持久化的快照，不接受前端传入。
        self.teaching_plan = dict(teaching_plan or {})
        style = (self.teaching_plan.get('preference_applied') or {}).get('style', 'auto')
        self.response_style = style
        self.task_route = route_task(self.question, style=style,
            course_names=[str(((teaching_context or {}).get('course') or {}).get('name') or '')])
        # Ignore legacy numeric tiers; use current routing even for old snapshots.
        self.collaborate = self.task_route.collaborate
        self.concise_mode = use_concise_mode(self.question, style)
        self.teaching_context = teaching_context or {}
        self.plan_warnings: list[str] = []
        self._publication_evidence: list[dict[str, Any]] = []
        self._plan_sequence = self._resolve_plan_sequence()
        # Restore the legacy opener on explicit planner failure; keep bounded collaboration.
        fallback_opener = (
            pick_opening(self.participants, self.question)
            if self.participants and self.teaching_plan.get("scheduler_fallback")
            else None
        )
        if fallback_opener:
            self._plan_sequence = [fallback_opener]
        if not self.collaborate:
            if self.participants:
                owner = fallback_opener or (
                    'mia' if style == 'hint_first' else preferred_responder(self.task_route.category)
                )
                self._plan_sequence = [owner if owner in self.participants else self.participants[0]]
        elif self.collaborate:
            self._plan_sequence = self._plan_sequence[:3]
            for candidate in [preferred_responder(self.task_route.category), *self.participants]:
                if len(self._plan_sequence) >= 2:
                    break
                if candidate in self.participants and candidate not in self._plan_sequence:
                    self._plan_sequence.append(candidate)
            if self.teaching_plan and len(self._plan_sequence) >= 2:
                self.teaching_plan['synthesis'] = {
                    'required': True, 'agent_id': self._plan_sequence[0],
                    'reason': '按实际需要协作后整合',
                }
        self._student_memories: list[dict[str, Any]] = []
        self._student_memories_loaded = False

    def _resolve_plan_sequence(self) -> list[str]:
        """计划候选序列：必须属于会话参与者；Planner 回退或空计划返回 []。"""
        plan = self.teaching_plan
        if not plan or plan.get("scheduler_fallback"):
            return []
        sequence: list[str] = []
        invalid: list[str] = []
        for item in plan.get("agents") or []:
            agent_id = item.get("agent_id")
            if agent_id not in self.participants:
                invalid.append(str(agent_id))
                continue
            if agent_id not in sequence:
                sequence.append(agent_id)
        if invalid:
            logger.warning("教学计划包含非参与者，已丢弃：%s", invalid)
            self.plan_warnings.extend(f"plan_invalid_agent:{item}" for item in invalid)
        return sequence

    def _next_planned(
        self,
        state: DiscussionState,
        *,
        exclude: str | None = None,
        preferred: str | None = None,
    ) -> str | None:
        """计划推进规则：未发言优先 → 尊重定向指定 → 一次定向回应 → 结束。"""
        done = set(state.get("finished_agents") or []) | set(
            state.get("passed_agents") or []
        )
        if exclude:
            done.add(exclude)
        spoken = state.get("spoken_counts") or {}
        # 同一 Agent 最多两轮：一轮主讲 + 一次定向回应，避免无意义循环。
        if (
            preferred in self._plan_sequence
            and preferred not in done
            and spoken.get(preferred, 0) < 2
        ):
            return preferred
        for agent_id in self._plan_sequence:
            if agent_id not in done and spoken.get(agent_id, 0) == 0:
                return agent_id
        disputes = [
            item
            for item in state.get("open_disputes") or []
            if item.get("challenger") in self._plan_sequence
            and item.get("target") in self._plan_sequence
        ]
        if disputes:
            target = disputes[-1].get("target")
            if target and target not in done and spoken.get(target, 0) < 2:
                return target
        return None

    def _next_agent(
        self, state: DiscussionState, after: str, preferred: str | None = None
    ) -> str | None:
        """有教学计划时只按计划候选推进；否则沿用旧的参与度轮转。"""
        if not self.collaborate:
            return None
        if self._plan_sequence:
            return self._next_planned(state, exclude=after, preferred=preferred)
        return self.next_agent(state, after, preferred)

    # ---------- manager ----------
    def check_budget(self, state: DiscussionState) -> str | None:
        if state.get("turn", 0) >= settings.task_max_turns:
            return "max_turns"
        if state.get("model_calls", 0) >= settings.task_max_model_calls:
            return "max_model_calls"
        if state.get("sent_count", 0) >= settings.task_max_messages:
            return "max_messages"
        spent = state.get("prompt_tokens", 0) + state.get("completion_tokens", 0)
        if spent >= settings.task_token_budget:
            return "token_budget"
        started = state.get("started_at") or time.monotonic()
        if time.monotonic() - started >= settings.task_max_seconds:
            return "timeout"
        return None

    def next_agent(
        self, state: DiscussionState, after: str, preferred: str | None = None
    ) -> str | None:
        finished = set(state.get("finished_agents") or [])
        if preferred in self.participants and preferred not in finished and preferred != after:
            return preferred
        spoken = state.get("spoken_counts") or {}
        order = {agent_id: index for index, agent_id in enumerate(self.participants)}
        candidates = [
            agent_id
            for agent_id in self.participants
            if agent_id != after and agent_id not in finished
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda item: (spoken.get(item, 0), order[item]))

    # ---------- prompt ----------
    def _content_limit(self) -> int:
        return ARTIFACT_CHARS if artifact_request(self.question) else MAX_CONTENT_CHARS

    def _output_tokens(self, profile: AgentProfile) -> int:
        # Reallocate within the existing global cap; no Provider policy change.
        requested = max(profile.runtime.max_output_tokens, 1600) if artifact_request(self.question) else profile.runtime.max_output_tokens
        return min(requested, settings.max_output_tokens)

    def _transcript(self, messages: list[dict[str, Any]]) -> tuple[str, dict[str, str]]:
        recent = messages[-MAX_TRANSCRIPT_MESSAGES:]
        aliases: dict[str, str] = {}
        lines: list[str] = []
        for index, message in enumerate(recent, start=1):
            alias = f"m{index}"
            aliases[alias] = message["id"]
            if message.get("sender_type") == "user":
                who = "用户"
            else:
                sender_id = message.get("sender_agent_id") or ""
                who = self._names.get(sender_id, sender_id or "参与者")
            content = str(message.get("content") or "").strip()
            # Published turns are already bounded. Prefix-only summaries hid
            # corrections and answers near the end of otherwise valid turns.
            content = content[:ARTIFACT_CHARS]
            receiver = message.get("receiver_agent_id")
            target = f" → {self._names.get(receiver, receiver)}" if receiver else ""
            lines.append(
                f"[{alias}] {who}{target}（{message.get('message_type')}）：{content}"
            )
        return "\n".join(lines) or "（尚无发言）", aliases

    def _system_prompt(
        self,
        profile: AgentProfile,
        memories: list[dict[str, Any]] | None = None,
        experiences: list[dict[str, Any]] | None = None,
        student_memories: list[dict[str, Any]] | None = None,
    ) -> str:
        tools = tool_permission_manager.tools_for(profile)
        tool_lines = "；".join(
            f"{name}（{tool.description[:60]}）" for name, tool in tools.items()
        ) or "无"
        participants = "、".join(f"{self._names[item]}（{item}）" for item in self.participants)
        participants += "，以及用户"
        memory_block = ""
        if memories:
            rows = "\n".join(
                f"- （{item.get('memory_type')}）{item.get('content')}" for item in memories
            )
            memory_block = (
                f"\n\n## 你记得的相关长期记忆（仅你私有）\n{rows}\n"
                "只在与当前问题相关时使用；无关或不确定时忽略。"
            )
        experience_block = ""
        if experiences:
            rows = "\n".join(
                f"- （{item.get('experience_type')}）{item.get('content')}"
                for item in experiences
            )
            experience_block = (
                f"\n\n## 可参考的已验证经验（仅你私有）\n{rows}\n"
                "仅在相关时借鉴，用于改善问题理解、交流方式、工具使用与协作策略；"
                "经验不改变你的核心 System Prompt、工具权限与安全规则，"
                "也不得据此修改其他 Agent 的配置。"
            )
        skill_block = skills_registry.render_candidates(profile, self.question)
        student_memory_block = ""
        if student_memories:
            rows = "\n".join(
                f"- （{item.get('memory_type')}）{item.get('content')}"
                for item in student_memories
            )
            student_memory_block = (
                f"\n\n## 当前学生个体记忆（仅本人，均有学习证据支持）\n{rows}\n"
                "只用于当前学生的个性化；不得推断或引用其他学生的学情，"
                "也不得把记忆当成新的知识事实。"
            )
        return (
            f"{profile.system_prompt}{skill_block}{memory_block}{experience_block}"
            f"{student_memory_block}\n\n"
            + PROTOCOL.format(participants=participants, tools=tool_lines)
            + "\n\n" + DELIVERY_INSTRUCTIONS
        )

    def _turn_brief(self, state: DiscussionState, profile: AgentProfile) -> str:
        """按讨论状态生成每轮协作提示：分工、未决分歧、收束与能力重点。"""
        if self.concise_mode:
            prior = [item for item in state.get('messages') or []
                     if item.get('sender_type') == 'agent' and item.get('content')]
            return ('## 简洁协作\n' + routing_guidance(self.task_route) +
                    ('当前已有主答。请核验；答案正确完整则WAIT且content为空，不重复答案，不只发表赞同。'
                     if prior else '当前尚无主答，直接给出用户所需答案。'))
        if not self.collaborate:
            return '## 本轮完成要求\n' + routing_guidance(self.task_route)
        spoken = state.get("spoken_counts") or {}
        counts = "、".join(
            f"{self._names.get(agent_id, agent_id)} {spoken.get(agent_id, 0)} 次"
            for agent_id in self.participants
        )
        blocks = [f"## 当前分工\n已发言次数：{counts}。"]
        disputes = list(state.get("open_disputes") or [])
        if disputes:
            rows = "\n".join(
                f"- {item['id']}："
                f"{self._names.get(item.get('challenger'), item.get('challenger'))}"
                f" 质疑 {self._names.get(item.get('target'), item.get('target'))}"
                f"「{item.get('claim', '')}」"
                for item in disputes[-4:]
            )
            blocks.append("## 尚未解决的分歧（回应时把 reply_to 指向编号）\n" + rows)
        else:
            blocks.append("## 尚未解决的分歧\n暂无。")
        turn = state.get("turn", 0)
        if turn >= 2 or any(value >= 2 for value in spoken.values()):
            blocks.append(
                '收束提示：只交付用户要求的产物和必要依据，不逐人复述或套用共识分歧模板。'
                '真实错误须明确撤回，只交代影响结论的分歧；无新信息时 WAIT。'
            )
        if profile.capability.collaboration_focus:
            blocks.append(
                "## 你的分工重点\n"
                + "、".join(profile.capability.collaboration_focus)
                + "。请优先贡献他人没有覆盖的部分，不要重复已有结论。"
            )
        return "\n\n".join(blocks)

    def _plan_block(self, profile: AgentProfile) -> str:
        """教学计划摘要：所有 Agent 共享，但分工按本人渲染。"""
        if self.concise_mode:
            return '## 本轮任务\n主答直接简答，其他参与者核验；无新证据或纠错时WAIT。不主动补讲先修、安排练习或重复总结。必要时依照原有权限核验来源。'
        plan = self.teaching_plan
        if not plan:
            return ""
        strategies = [str(item) for item in (plan.get("strategies") or [])]
        lines = [
            "## 教学计划（后端 Planner 生成，必须遵守）",
            f"问题类型：{plan.get('problem_type')}；教学目标：{plan.get('teaching_goal')}；"
            f"深度：{plan.get('depth')}",
            f"主策略：{strategies[0] if strategies else '未指定'}；"
            f"策略组合：{'、'.join(strategies) or '未指定'}",
            f"本轮计划参与者：{'、'.join(self._plan_sequence) or '（未指定，按回退调度）'}",
        ]
        mine = next(
            (
                item
                for item in plan.get("agents") or []
                if item.get("agent_id") == profile.id
            ),
            None,
        )
        if mine:
            focus = "、".join(mine.get("focus") or []) or "按你的能力画像"
            lines.append(
                f"你的分工（{mine.get('role')}）：{focus}；理由：{mine.get('reason')}"
            )
        pref = plan.get("preference_applied") or {}
        if pref.get("first_round") == "hint_only":
            lines.append("用户要求先给提示：本轮只给提示或追问，不要公布完整答案。")
        depth = plan.get("depth")
        if depth == "intuitive":
            lines.append("深度要求：先给直观理解，再补充术语与来源。")
        elif depth == "deep":
            lines.append("深度要求：给出严格推导、成立条件与适用边界。")
        elif depth == "transfer":
            lines.append("深度要求：明确跨课程/跨章节的知识迁移路径与差异。")
        return "\n".join(lines)

    def _teaching_context_block(self, agent_id: str) -> str:
        if not self.teaching_context:
            return ""
        try:
            ctx = TeachingContext.from_dict(self.teaching_context)
        except Exception:  # noqa: BLE001 - 快照损坏时降级，不阻塞讨论
            logger.warning("教学上下文快照解析失败，已跳过注入")
            return ""
        return render_for_agent(ctx, agent_id)

    def _request_messages(
        self,
        profile: AgentProfile,
        state: DiscussionState,
        memories: list[dict[str, Any]] | None = None,
        experiences: list[dict[str, Any]] | None = None,
        student_memories: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        transcript, aliases = self._transcript(state.get("messages") or [])
        spoken = (state.get("spoken_counts") or {}).get(profile.id, 0)
        blocks = [f"## 用户当前问题\n{self.question}"]
        blocks.append(response_guidance(self.question, style=self.response_style))
        blocks.append('## 本轮回答方式\n' + routing_guidance(self.task_route))
        blocks.append("## 工具参数语义\ncourse_id 只能使用已确认的实际课程ID；当前绑定课程的查询省略course_id即可。"
                      "不要传term、version_code、课程名称或curriculum_course_id替代course_id。"
                      "方向仅all/prerequisite/successor/related，后续方向用successor，不用follow_up。"
                      "关系查询失败不能推断全库无资料；交接前核对参与者真实工具权限。")
        if forbid_new_exercises(self.question):
            blocks.append("用户当前禁止新出题：只处理已有题目或提供提示，不调用exercise_generate，不另出检查题。")
        if exercise_request(self.question):
            blocks.append("## 练习证据要求\n现在调用 exercise_generate 生成有资料约束的练习。"
                "根据原请求填写数量；递增要求传 progression=true，未限制答案时 include_answer=true。"
                "保留题干、对应答案与步骤。generated=false 时不得改用内部知识编题。")
        if course_prerequisite_request(self.question):
            blocks.append(
                "## 课程关系证据要求\n用户问的是课程层面的先修。"
                "优先调用 course_relation_query 核验；本地项目文档检索未命中不代表课程库无记录。"
                "若你无权使用该工具，请交给可用的参与者，不能先断言没有课程数据。"
                "在本次课程关系工具证据出现前，不要把知识点名称当作课程名单公开；"
                "无权限时简短提出核验交接即可。内部实体ID不是课程代码，代码未返回则保持未知。"
            )
        plan_block = self._plan_block(profile)
        if plan_block:
            blocks.append(plan_block)
        context_block = self._teaching_context_block(profile.id)
        if context_block:
            blocks.append(context_block)
        blocks.append(f"## 公开讨论记录\n{transcript}")
        if self._publication_evidence:
            blocks.append('## 本次已实际取得的课程证据\n'+tool_message({'course_evidence':self._publication_evidence}))
        blocks.append(self._turn_brief(state, profile))
        blocks.append(
            f"## 你的状态\n你已经发言 {spoken} 次。"
            f"本轮请自主选择 action；记住只输出 JSON。"
        )
        user = "\n\n".join(blocks)
        if self.classroom_context_block:
            user += "\n\n" + self.classroom_context_block
        return [
            {
                "role": "system",
                "content": self._system_prompt(
                    profile, memories, experiences, student_memories
                ),
            },
            {"role": "user", "content": user},
        ], aliases

    async def _load_student_memories(self) -> list[dict[str, Any]]:
        """只加载当前课堂创建者（学生本人）的个体记忆；教师课堂不加载。"""
        if self._student_memories_loaded:
            return self._student_memories
        self._student_memories_loaded = True
        if not settings.student_memory_enabled:
            return []
        try:
            async with SessionLocal() as session:
                conversation = await session.get(Conversation, self.conversation_id)
                if (
                    conversation is None
                    or not conversation.created_by
                    or not conversation.course_id
                ):
                    return []
                user = await session.get(User, conversation.created_by)
                if user is None or user.role != STUDENT:
                    return []
                self._student_memories = await student_memory_manager.retrieve(
                    school_id=user.school_id,
                    course_id=conversation.course_id,
                    student_id=user.id,
                    query=self.question,
                )
        except Exception as exc:  # noqa: BLE001 - 记忆失败不阻塞课堂
            logger.warning("学生个体记忆加载失败：%s", exc)
            self._student_memories = []
        return self._student_memories

    # ---------- persistence ----------
    async def _record_decision(
        self, agent_id: str, decision: dict[str, Any], turn: int
    ) -> None:
        try:
            async with SessionLocal() as session:
                session.add(
                    TaskEvent(
                        event_type="agent.decision",
                        conversation_id=self.conversation_id,
                        task_id=self.task_id,
                        agent_id=agent_id,
                        payload={
                            "action": decision["action"],
                            "receiver": decision.get("receiver"),
                            "reason": decision.get("reason", ""),
                            "turn": turn,
                            "fallback": decision.get("fallback", False),
                        },
                    )
                )
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - 审计失败不影响讨论
            logger.warning("决策事件写入失败：%s", exc)

    async def _publish(
        self,
        *,
        agent_id: str,
        message_type: str,
        content: str,
        receiver: str | None,
        decision: dict[str, Any],
        reply_to: str | None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        # Common last boundary covers native/JSON tools, synthesis and budget
        # wrap-up as well as ordinary turns. Never certify a failed draft.
        publication_gaps = delivery_gaps(self.question, content, self._publication_evidence)
        if publication_gaps:
            await event_broker.emit('publication_check_failed',conversation_id=self.conversation_id,
                task_id=self.task_id,agent_id=agent_id,
                payload={'gap_count':len(publication_gaps),'message_type':message_type,
                         'status':'unverified','issues':publication_gaps,
                         'candidate_sha256':hashlib.sha256(content.encode('utf-8')).hexdigest(),
                         'candidate_characters':len(content)})
            content = ('本条回答未通过发布前核验，暂不作为已核实结论。\n未完成项：'
                       + '；'.join(publication_gaps)
                       + '。本任务不再追加自动修复；相关专业结论仍需复核。')
            extra = {**(extra or {}),'publication_check':{'status':'unverified','issues':publication_gaps}}
        # 课堂引用门控：仅当会话绑定课堂上下文（available_pages 非 None）时生效。
        # 命中非法页码则拒绝发布：不落库、不推送，仅发 citation_rejected 事件。
        if self.classroom_available_pages is not None:
            verdict = verify_citation(content, self.classroom_available_pages)
            if not verdict.ok:
                await event_broker.emit(
                    "citation_rejected",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=agent_id,
                    payload={
                        "attempted_citations": verdict.attempted,
                        "available_pages": verdict.available,
                        "invalid_citations": verdict.invalid,
                        "reason": verdict.reason,
                        "message_type": message_type,
                    },
                )
                logger.info(
                    "引用校验失败，拒绝发布：agent=%s attempted=%s available=%s",
                    agent_id,
                    verdict.attempted,
                    verdict.available,
                )
                return None
        metadata = {
            "action": decision["action"],
            "reason": decision.get("reason", ""),
            "model": registry.get(agent_id).runtime.model,
            "response_mode": "concise" if self.concise_mode else "standard",
            "collaborate": self.collaborate,
            "answer_style": self.task_route.answer_style,
            "task_category": self.task_route.category,
        }
        if extra:
            metadata.update(extra)
        await self._emit_status(agent_id, "speaking", "正在发言")
        bus_message = await message_bus.publish(
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            sender_agent_id=agent_id,
            receiver_agent_id=receiver,
            message_type=message_type,
            content=content,
            reply_to_message_id=reply_to,
            metadata=metadata,
        )
        return bus_message.to_dict()

    def _remember_publication_evidence(self, name: str, result: ToolResult) -> None:
        if name != 'course_relation_query' or not result.ok or not isinstance(result.result,dict):
            return
        payload = result.result
        if payload.get('ok') is True:
            # Only permission-filtered course evidence; no prompt/documents or
            # student profiles. Persist across turns/checkpoint resumes.
            record = {key:payload[key] for key in ('ok','direction','course','curriculum_course',
                      'prerequisites','follow_ups','curriculum') if key in payload}
            if record not in self._publication_evidence:
                self._publication_evidence.append(record)
                self._publication_evidence = self._publication_evidence[-12:]

    # ---------- realtime events（只发送公开可观测信息，不含思维链） ----------
    async def _emit_status(self, agent_id: str, status: str, detail: str | None = None) -> None:
        payload: dict[str, Any] = {"status": status}
        if detail:
            payload["detail"] = detail
        await event_broker.emit(
            "agent_status_changed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=agent_id,
            payload=payload,
        )

    async def _emit_agent_started(self, profile: AgentProfile) -> None:
        await event_broker.emit(
            "agent_started",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=profile.id,
            payload={
                "name": profile.name,
                "role_label": profile.role_label,
                "avatar": profile.avatar,
                "theme_color": profile.theme_color,
            },
        )

    async def _emit_message_event(
        self, agent_id: str, message_type: str, message: dict[str, Any]
    ) -> None:
        """按消息类型补发 agent_question / agent_challenge / agent_handoff。"""
        receiver = message.get("receiver_agent_id")
        if message_type == "question":
            await event_broker.emit(
                "agent_question",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={
                    "message_id": message["id"],
                    "content": message.get("content", ""),
                    "receiver_agent_id": None,
                },
            )
        elif message_type == "challenge":
            await event_broker.emit(
                "agent_challenge",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={
                    "message_id": message["id"],
                    "content": message.get("content", ""),
                    "receiver_agent_id": receiver,
                },
            )
        elif receiver and message_type in {"message", "handoff", "request_help"}:
            await event_broker.emit(
                "agent_handoff",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={
                    "message_id": message["id"],
                    "content": message.get("content", ""),
                    "receiver_agent_id": receiver,
                },
            )

    # ---------- graph ----------
    def build_graph(self):
        builder = StateGraph(DiscussionState)
        builder.add_node("dispatch", self._dispatch)
        builder.add_node("agent_turn", self._agent_turn)
        builder.add_node("finalize", self._finalize)
        builder.add_edge(START, "dispatch")
        return builder.compile(checkpointer=memory_runtime.checkpointer)

    def _plan_end_node(self) -> str:
        """有计划时先进入 finalize（质量检查 + 必要整合），否则保持旧行为。"""
        return "finalize" if self._plan_sequence else END

    async def _dispatch(self, state: DiscussionState) -> Command:
        reason = self.check_budget(state)
        if reason:
            return Command(goto=END, update={"stop_reason": reason})
        if not self.participants:
            return Command(goto=END, update={"stop_reason": "no_participants"})
        if self._plan_sequence:
            # 计划模式：只按 plan.agents 顺序推进，未入计划者不发言。
            nxt = self._next_planned(state)
            if nxt is None:
                return Command(
                    goto="finalize",
                    update={"started_at": state.get("started_at") or time.monotonic()},
                )
            return Command(
                goto="agent_turn",
                update={
                    "active_agent": nxt,
                    "started_at": state.get("started_at") or time.monotonic(),
                },
            )
        opening = pick_opening(self.participants, self.question)
        return Command(
            goto="agent_turn",
            update={
                "active_agent": opening,
                "started_at": state.get("started_at") or time.monotonic(),
            },
        )

    async def _agent_turn(self, state: DiscussionState) -> Command:
        if 'publication_evidence' in state:
            self._publication_evidence = list(state['publication_evidence'])
        agent_id = state.get("active_agent") or self.participants[0]
        reason = self.check_budget(state)
        if reason:
            return Command(goto=END, update={"stop_reason": reason})
        if agent_id not in self.participants:
            # 断点恢复可能引用了已不在课堂中的 Agent；直接终止，绝不越权发言
            logger.warning(
                "非参与者被调度：%s（当前参与者：%s）", agent_id, self.participants
            )
            return Command(goto=END, update={"stop_reason": "participant_violation"})
        if self._plan_sequence and agent_id not in self._plan_sequence:
            # 恢复旧检查点或计划变更：重新交给 dispatch 按计划选择，不让计划外 Agent 发言。
            logger.warning("调度到计划外 Agent：%s（计划：%s）", agent_id, self._plan_sequence)
            return Command(goto="dispatch", update={})

        profile = registry.get(agent_id)
        await self._emit_agent_started(profile)
        await self._emit_status(agent_id, "thinking", "正在思考")
        provider = model_registry.get(
            model=profile.runtime.model,
            temperature=profile.runtime.temperature,
            max_tokens=min(profile.runtime.max_output_tokens, settings.max_output_tokens),
        )
        memories = await memory_manager.retrieve(agent_id, self.question)
        memory_keys = [item["key"] for item in memories]
        experiences = await experience_manager.retrieve(agent_id, self.question)
        experience_ids = [item["id"] for item in experiences]
        student_memories = await self._load_student_memories()
        messages, aliases = self._request_messages(
            profile, state, memories, experiences, student_memories
        )
        max_tokens = self._output_tokens(profile)
        context = ToolContext(
            agent_id=agent_id,
            task_id=self.task_id,
            conversation_id=self.conversation_id,
            call_counts=dict(state.get("tool_call_counts") or {}),
            success_counts=dict(state.get("tool_success_counts") or {}),
            max_calls=self._tool_max_calls.get(agent_id, {}),
            total_max_calls=settings.task_max_tool_calls,
        )
        tools = task_tools(tool_permission_manager.tools_for(profile, context), self.question, self.teaching_context or {})
        schemas = [tool.to_openai_tool() for tool in tools.values()] or None
        native_tools = bool(schemas) and bool(
            getattr(provider, "supports_native_tools", False)
        )

        # 本轮真实模型调用：原生 Tool Calling 多轮循环 → JSON 决策
        spent_prompt = state.get("prompt_tokens", 0)
        spent_completion = state.get("completion_tokens", 0)
        model_calls = state.get("model_calls", 0)
        working = list(messages)
        tool_rounds = 0
        tool_meta: dict[str, Any] | None = None
        response = None
        delivery_repairs = state.get("delivery_repairs", 0)
        delivery_results: list[dict[str, Any]] = []

        # 工具 schema 也占用真实 prompt token，预算估算必须计入
        schema_tokens = (
            estimate_tokens(json.dumps(schemas, ensure_ascii=False)) if schemas else 0
        )
        prompt_estimate = estimate_messages_tokens(messages) + schema_tokens
        if model_calls:
            prompt_estimate = max(
                prompt_estimate, int(spent_prompt / model_calls)
            )
        if needs_wrap_up(
            remaining_tokens=settings.task_token_budget
            - (spent_prompt + spent_completion),
            prompt_tokens=prompt_estimate,
            reserve_tokens=settings.task_final_reserve_tokens,
        ):
            # 继续正常讨论会挤占收尾预算，先让当前 Agent 给出最终结论
            return await self._wrap_up_turn(
                profile=profile,
                agent_id=agent_id,
                state=state,
                spent_tokens=spent_prompt + spent_completion,
            )

        while True:
            if model_calls >= settings.task_max_model_calls:
                return Command(goto=END, update={
                    "stop_reason": "max_model_calls", "model_calls": model_calls,
                    "prompt_tokens": spent_prompt, "completion_tokens": spent_completion,
                    "tool_call_counts": dict(context.call_counts),
                    "tool_success_counts": dict(context.success_counts),
                    "delivery_repairs": delivery_repairs,
                })
            allow_tools = native_tools and tool_rounds < MAX_NATIVE_TOOL_ROUNDS
            plan = plan_model_call(
                spent_tokens=spent_prompt + spent_completion,
                prompt_tokens=estimate_messages_tokens(working)
                + (schema_tokens if allow_tools else 0),
                requested_tokens=max_tokens,
                budget=settings.task_token_budget,
            )
            if not plan.allowed:
                # 单轮内工具结果撑大上下文时，用紧凑 prompt 收尾，而不是硬截断
                return await self._wrap_up_turn(
                    profile=profile,
                    agent_id=agent_id,
                    state={**state, "model_calls": model_calls, "prompt_tokens": spent_prompt,
                           "completion_tokens": spent_completion, "delivery_repairs": delivery_repairs,
                           "tool_call_counts": dict(context.call_counts), "tool_success_counts": dict(context.success_counts)},
                    spent_tokens=spent_prompt + spent_completion,
                    materials=delivery_results,
                )
            try:
                tool_choice = "auto" if allow_tools else None
                if (allow_tools and tool_rounds == 0 and course_prerequisite_request(self.question)
                        and "course_relation_query" in tools):
                    # Task-specific routing, still through normal permission and
                    # execution checks. No forced search for unrelated questions.
                    tool_choice = {"type": "function", "function": {"name": "course_relation_query"}}
                elif (allow_tools and tool_rounds == 0 and exercise_request(self.question)
                        and "exercise_generate" in tools
                        and not any(exercise_blocks(str(m.get("content") or ""))
                                    for m in state.get("messages") or [] if m.get("sender_type") == "agent")):
                    tool_choice = {"type": "function", "function": {"name": "exercise_generate"}}
                response = await provider.complete(
                    working,
                    tools=schemas if allow_tools else None,
                    tool_choice=tool_choice,
                    response_format=None if allow_tools else {"type": "json_object"},
                    max_tokens=plan.max_tokens,
                    temperature=profile.runtime.temperature,
                )
            except ModelError as exc:
                if exc.kind != "api_error":
                    raise
                # 兼容不支持 response_format / tools 组合的模型
                response = await provider.complete(
                    working,
                    tools=schemas if allow_tools else None,
                    tool_choice=tool_choice,
                    max_tokens=plan.max_tokens,
                    temperature=profile.runtime.temperature,
                )
            model_calls += 1
            spent_prompt += response.usage.prompt_tokens
            spent_completion += response.usage.completion_tokens

            if not allow_tools or not response.tool_calls:
                draft = parse_decision(response.content, agent_id, self.participants,
                                       content_limit=self._content_limit())
                denied_materials = [r for r in delivery_results if r.get("generated") is False]
                if (exercise_request(self.question) and denied_materials
                        and not any(r.get("generated") for r in delivery_results)
                        and exercise_blocks(draft.get("content", ""))):
                    response.content = json.dumps({"action": "RESPOND", "content": (
                        "本次未交付练习：出题工具未返回有依据的题目。"
                        + str(denied_materials[-1].get("message") or "请补充可访问的课程资料后再试。")
                    )}, ensure_ascii=False)
                    draft = parse_decision(response.content, agent_id, self.participants)
                gaps = delivery_gaps(self.question, draft.get("content", ""), [*self._publication_evidence,*delivery_results])
                if (gaps and draft["action"] in {"RESPOND", "FINISH"}
                        and delivery_repairs < 1
                        and model_calls < settings.task_max_model_calls
                        and time.monotonic() - (state.get("started_at") or time.monotonic()) < settings.task_max_seconds):
                    repair_messages = [*working, {"role": "assistant", "content": response.content},
                        {"role": "user", "content": (
                            "交付检查发现明确缺口：" + "；".join(gaps)
                            + "。这是本任务唯一一次补全机会。按原请求和来源约束补全正文；"
                            "只修复指出的缺口，保留其余已正确的题目、数据和答案，不重新组织全套练习。"
                            "已有工具结果请复用，未执行的检索现在调用允许的工具。"
                            "受限或缺资料则说明实际缺口，不伪造结果。仍按协作 JSON 协议返回。"
                        )}]
                    repair_plan = plan_model_call(spent_tokens=spent_prompt + spent_completion,
                        prompt_tokens=estimate_messages_tokens(repair_messages) + (schema_tokens if allow_tools else 0),
                        requested_tokens=max_tokens, budget=settings.task_token_budget)
                    if repair_plan.allowed:
                        delivery_repairs += 1
                        working = repair_messages
                        await event_broker.emit("delivery_repair_started", conversation_id=self.conversation_id,
                            task_id=self.task_id, agent_id=agent_id,
                            payload={"attempt": delivery_repairs, "max_attempts": 1, "gap_count": len(gaps)})
                        continue
                if gaps:
                    await event_broker.emit("delivery_incomplete", conversation_id=self.conversation_id,
                        task_id=self.task_id, agent_id=agent_id,
                        payload={"repair_attempts": delivery_repairs, "gap_count": len(gaps)})
                break

            tool_rounds += 1
            working.append(
                {
                    "role": "assistant",
                    "content": response.content or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments, ensure_ascii=False),
                            },
                        }
                        for call in response.tool_calls
                    ],
                }
            )
            await self._announce_tool_calls(profile, response.tool_calls)
            results = await tool_executor.execute_batch(
                calls=response.tool_calls,
                tools=tools,
                context=context,
                task_id=self.task_id,
                conversation_id=self.conversation_id,
            )
            for call, result in zip(response.tool_calls, results):
                await self._publish_tool_result(profile, call, result)
                if result.ok and isinstance(result.result, dict):
                    delivery_results.append(result.result)
                    usage = result.result.get("usage") if call.name == "exercise_generate" else None
                    if isinstance(usage, dict):
                        await event_broker.emit("material_generation_usage", conversation_id=self.conversation_id,
                            task_id=self.task_id, agent_id=agent_id,
                            payload={"tool_call_id": call.id,
                                "prompt_tokens": max(0, int(usage.get("prompt_tokens") or 0)),
                                "completion_tokens": max(0, int(usage.get("completion_tokens") or 0))})
                working.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": tool_message(present_evidence(result.to_payload(), call.name)),
                    }
                )
                tool_meta = {
                    "tool": call.name,
                    "ok": result.ok,
                    "error": result.error,
                    "duration_ms": result.duration_ms,
                }

        assert response is not None
        # 原生工具循环结束后，若最后一条不是 JSON 决策，再补一次纯 JSON 决策调用
        if (native_tools and tool_rounds > 0 and _extract_json(response.content) is None
                and model_calls < settings.task_max_model_calls):
            plan = plan_model_call(
                spent_tokens=spent_prompt + spent_completion,
                prompt_tokens=estimate_messages_tokens(working),
                requested_tokens=max_tokens,
                budget=settings.task_token_budget,
            )
            if plan.allowed:
                try:
                    final = await provider.complete(
                        working,
                        response_format={"type": "json_object"},
                        max_tokens=plan.max_tokens,
                        temperature=profile.runtime.temperature,
                    )
                except ModelError as exc:
                    if exc.kind != "api_error":
                        raise
                    final = await provider.complete(
                        working,
                        max_tokens=plan.max_tokens,
                        temperature=profile.runtime.temperature,
                    )
                model_calls += 1
                spent_prompt += final.usage.prompt_tokens
                spent_completion += final.usage.completion_tokens
                response = final
            else:
                return await self._wrap_up_turn(
                    profile=profile,
                    agent_id=agent_id,
                    state={**state, "model_calls": model_calls, "prompt_tokens": spent_prompt,
                           "completion_tokens": spent_completion, "delivery_repairs": delivery_repairs,
                           "tool_call_counts": dict(context.call_counts), "tool_success_counts": dict(context.success_counts)},
                    spent_tokens=spent_prompt + spent_completion,
                    materials=delivery_results,
                )

        turn = state.get("turn", 0) + 1
        update: dict[str, Any] = {
            "delivery_repairs": delivery_repairs,
            "publication_evidence": list(self._publication_evidence),
            "turn": turn,
            "model_calls": model_calls,
            "prompt_tokens": spent_prompt,
            "completion_tokens": spent_completion,
            "tool_call_counts": dict(context.call_counts),
            "tool_success_counts": dict(context.success_counts),
        }
        decision = parse_decision(response.content, agent_id, self.participants,
                                  content_limit=self._content_limit())

        decision_meta: dict[str, Any] | None = None
        if decision["action"] == "USE_TOOL":
            decision, followup_usage, decision_meta = await self._run_tool(
                profile, messages, response.content, decision, update, context
            )
            update["model_calls"] += 1
            update["prompt_tokens"] += followup_usage[0]
            update["completion_tokens"] += followup_usage[1]
            tool_meta = decision_meta or tool_meta

        if (decision['action'] in {'RESPOND', 'FINISH'}
                and not decision.get('reply_to') and not decision.get('receiver')):
            # Exact duplicates provide no new contribution. Preserve challenges,
            # substantive corrections and all nonidentical answers for inspection.
            body = re.sub(r'\s+', '', str(decision.get('content') or '')).strip('。.!！')
            previous = [item for item in state.get('messages') or []
                        if item.get('sender_type') == 'agent'
                        and item.get('sender_agent_id') != agent_id]
            if body and any(body == re.sub(r'\s+', '', str(item.get('content') or '')).strip('。.!！')
                            for item in previous):
                decision = {**decision, 'action': 'WAIT', 'content': '',
                            'reason': '核验结果重复已有答案，无新增贡献，跳过公开发言'}
                await event_broker.emit('duplicate_answer_skipped', conversation_id=self.conversation_id,
                                       task_id=self.task_id, agent_id=agent_id,
                                       payload={'reason': 'identical_answer'})
        await self._record_decision(agent_id, decision, turn)
        update["actions"] = [
            {
                "agent": agent_id,
                "turn": turn,
                "action": decision["action"],
                "receiver": decision.get("receiver"),
                "reason": decision.get("reason", ""),
            }
        ]

        finished = list(state.get("finished_agents") or [])
        spoken = dict(state.get("spoken_counts") or {})
        sent_count = state.get("sent_count", 0)
        consecutive_waits = state.get("consecutive_waits", 0)
        reply_to = aliases.get(decision.get("reply_to") or "", decision.get("reply_to"))
        action = decision["action"]

        # 分歧归属：回应某条质疑即视为该分歧已被处理
        disputes = list(state.get("open_disputes") or [])
        resolved = state.get("resolved_disputes", 0)
        if reply_to:
            before = len(disputes)
            disputes = [item for item in disputes if item.get("id") != reply_to]
            resolved += before - len(disputes)
        update["open_disputes"] = disputes
        update["resolved_disputes"] = resolved

        if action == "WAIT":
            await self._emit_status(agent_id, "waiting", "本轮不发言，等待其他参与者")
            update["consecutive_waits"] = consecutive_waits + 1
            update["spoken_counts"] = spoken
            if self._plan_sequence:
                update["passed_agents"] = [
                    *(state.get("passed_agents") or []),
                    agent_id,
                ]
            wait_limit = (
                len(self._plan_sequence)
                if self._plan_sequence
                else len(self.participants)
            )
            if consecutive_waits + 1 >= wait_limit:
                update["stop_reason"] = "no_participant_willing"
                return Command(goto=END, update=update)
            nxt = self._next_agent(state, agent_id, decision.get("next_speaker"))
            if nxt is None:
                update["stop_reason"] = "finish"
                return Command(goto=self._plan_end_node(), update=update)
            update["active_agent"] = nxt
            return Command(goto="agent_turn", update=update)

        if action == "FINISH":
            if agent_id not in finished:
                finished.append(agent_id)
            update["finished_agents"] = finished
            update["spoken_counts"] = spoken
            update["consecutive_waits"] = 0
            if decision.get("content"):
                published = await self._publish(
                    agent_id=agent_id,
                    message_type="conclusion",
                    content=decision["content"],
                    receiver=None,
                    decision=decision,
                    reply_to=reply_to,
                )
                if published is not None:
                    update["messages"] = [published]
                    sent_count += 1
                    update["sent_count"] = sent_count
            await self._emit_status(agent_id, "completed", "已结束本轮参与")
            await event_broker.emit(
                "agent_completed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={"status": "completed"},
            )
            nxt = self._next_agent(state, agent_id, decision.get("next_speaker"))
            if nxt is None:
                update["stop_reason"] = "finish"
                return Command(goto=self._plan_end_node(), update=update)
            update["active_agent"] = nxt
            return Command(goto="agent_turn", update=update)

        if action == "ASK_USER":
            published = await self._publish(
                agent_id=agent_id,
                message_type="question",
                content=decision["content"],
                receiver=None,
                decision=decision,
                reply_to=reply_to,
            )
            if published is None:
                # 引用被拒：不进入等待用户状态，流转给下一位 Agent
                nxt = self._next_agent(state, agent_id, decision.get("next_speaker"))
                if nxt is None:
                    update["stop_reason"] = "finish"
                    return Command(goto=END, update=update)
                update["active_agent"] = nxt
                return Command(goto="agent_turn", update=update)
            update["messages"] = [published]
            update["sent_count"] = sent_count + 1
            update["spoken_counts"] = {**spoken, agent_id: spoken.get(agent_id, 0) + 1}
            update["stop_reason"] = "waiting_user"
            await self._emit_message_event(agent_id, "question", published)
            await self._emit_status(agent_id, "waiting", "等待用户回答")
            return Command(goto=END, update=update)

        message_type = {
            "RESPOND": "response",
            "MESSAGE_AGENT": "handoff" if action == "HANDOFF" else "message",
            "REQUEST_HELP": "request_help",
            "CHALLENGE": "challenge",
        }.get(action, "response")
        extra = {"tool": tool_meta, "memory_keys": memory_keys, "experience_ids": experience_ids}
        published = await self._publish(
            agent_id=agent_id,
            message_type=message_type,
            content=decision["content"],
            receiver=decision.get("receiver"),
            decision=decision,
            reply_to=reply_to,
            extra=extra,
        )
        if published is not None:
            update["messages"] = [published]
            update["sent_count"] = sent_count + 1
            update["spoken_counts"] = {**spoken, agent_id: spoken.get(agent_id, 0) + 1}
            update["consecutive_waits"] = 0
            if action == "CHALLENGE" and decision.get("receiver"):
                # 记录未决分歧，供后续轮次定向回应与收束
                update["open_disputes"] = [
                    *disputes,
                    {
                        "id": published["id"],
                        "challenger": agent_id,
                        "target": decision.get("receiver"),
                        "claim": (decision.get("content") or "")[:80],
                        "turn": turn,
                    },
                ]
            await self._emit_message_event(agent_id, message_type, published)
        await self._emit_status(agent_id, "waiting", "等待其他 Agent 发言")

        nxt = self._next_agent(
            state, agent_id, decision.get("receiver") or decision.get("next_speaker")
        )
        if nxt is None:
            update["stop_reason"] = "finish"
            return Command(goto=self._plan_end_node(), update=update)
        update["active_agent"] = nxt
        return Command(goto="agent_turn", update=update)

    # ---------- native tool events ----------
    async def _announce_tool_calls(
        self, profile: AgentProfile, calls: list[ToolCallRequest]
    ) -> None:
        for call in calls:
            await event_broker.emit(
                "agent_tool_call",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=profile.id,
                payload={
                    "call_id": call.id,
                    "tool": call.name,
                    "arguments": call.arguments,
                    "mode": "native",
                },
            )
            await self._emit_status(profile.id, "tool_calling", f"调用工具 {call.name}")
            if call.name == "use_skill":
                await event_broker.emit(
                    "skill_selected",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=profile.id,
                    payload={
                        "call_id": call.id,
                        "skill": call.arguments.get("skill"),
                        "inputs": call.arguments.get("input"),
                    },
                )

    async def _publish_tool_result(
        self, profile: AgentProfile, call: ToolCallRequest, result: ToolResult
    ) -> None:
        self._remember_publication_evidence(call.name,result)
        if call.name == "use_skill":
            skill_payload = result.result if isinstance(result.result, dict) else {}
            await event_broker.emit(
                "skill_loaded" if result.ok else "skill_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=profile.id,
                payload={
                    "call_id": call.id,
                    "skill": skill_payload.get("skill") or call.arguments.get("skill"),
                    "steps": skill_payload.get("steps") or [],
                    "required_inputs": skill_payload.get("required_inputs") or [],
                    "error": result.error,
                },
            )
            if result.ok:
                await event_broker.emit(
                    "skill_completed",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=profile.id,
                    payload={"call_id": call.id, "skill": skill_payload.get("skill")},
                )
        await event_broker.emit(
            "tool_completed" if result.ok else "tool_failed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=profile.id,
            payload={
                "call_id": call.id,
                "tool": call.name,
                "ok": result.ok,
                "duration_ms": result.duration_ms,
                "error": result.error,
                "result": json.dumps(result.to_payload(), ensure_ascii=False)[:500],
            },
        )
        await self._emit_status(profile.id, "thinking", "正在整理工具结果")

    async def _run_tool(
        self,
        profile: AgentProfile,
        messages: list[dict[str, Any]],
        raw_decision: str,
        decision: dict[str, Any],
        update: dict[str, Any],
        context: ToolContext,
    ) -> tuple[dict[str, Any], tuple[int, int], dict[str, Any]]:
        tool_spec = decision.get("tool") or {}
        name = str(tool_spec.get("name", ""))
        arguments = tool_spec.get("arguments") or {}
        call_id = f"{self.task_id}:{profile.id}:{update.get('turn', 0)}:{name}"
        tools = task_tools(tool_permission_manager.tools_for(profile, context), self.question, self.teaching_context or {})
        await event_broker.emit(
            "agent_tool_call",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=profile.id,
            payload={
                "call_id": call_id,
                "tool": name,
                "arguments": arguments,
                "mode": "decision",
            },
        )
        await self._emit_status(profile.id, "tool_calling", f"调用工具 {name}")
        await event_broker.emit(
            "tool_started",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=profile.id,
            payload={"call_id": call_id, "tool": name, "arguments": arguments},
        )
        if name == "use_skill":
            await event_broker.emit(
                "skill_selected",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=profile.id,
                payload={
                    "call_id": call_id,
                    "skill": (arguments or {}).get("skill") if isinstance(arguments, dict) else None,
                    "inputs": (arguments or {}).get("input") if isinstance(arguments, dict) else None,
                },
            )
        result = await tool_executor.execute(
            name=name,
            arguments=arguments if isinstance(arguments, dict) else {},
            tool=tools.get(name),
            context=context,
            task_id=self.task_id,
            conversation_id=self.conversation_id,
            call_id=call_id,
        )
        self._remember_publication_evidence(name,result)
        update['publication_evidence'] = list(self._publication_evidence)
        if name == "use_skill":
            skill_payload = result.result if isinstance(result.result, dict) else {}
            evaluation = skill_payload.get("evaluation") or {}
            skill_name = skill_payload.get("skill") or (
                (arguments or {}).get("skill") if isinstance(arguments, dict) else None
            )
            await event_broker.emit(
                "skill_loaded" if result.ok else "skill_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=profile.id,
                payload={
                    "call_id": call_id,
                    "skill": skill_name,
                    "status": skill_payload.get("status"),
                    "steps": skill_payload.get("steps") or [],
                    "required_inputs": skill_payload.get("required_inputs") or [],
                    "required_tools": skill_payload.get("required_tools") or [],
                    "error": result.error,
                },
            )
            if evaluation:
                await event_broker.emit(
                    "skill_evaluated",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=profile.id,
                    payload={
                        "call_id": call_id,
                        "skill": skill_name,
                        "status": evaluation.get("status"),
                        "issues": evaluation.get("issues") or [],
                    },
                )
            if result.ok and evaluation.get("status") == "passed":
                await event_broker.emit(
                    "skill_completed",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=profile.id,
                    payload={"call_id": call_id, "skill": skill_name},
                )
        result_summary = json.dumps(result.to_payload(), ensure_ascii=False)[:500]
        await event_broker.emit(
            "tool_completed" if result.ok else "tool_failed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=profile.id,
            payload={
                "call_id": call_id,
                "tool": name,
                "ok": result.ok,
                "duration_ms": result.duration_ms,
                "error": result.error,
                "result": result_summary,
            },
        )
        await self._emit_status(profile.id, "thinking", "正在整理工具结果")
        update["tool_call_counts"] = context.call_counts
        update["tool_success_counts"] = context.success_counts
        followup = [
            *messages,
            {"role": "assistant", "content": raw_decision},
            {
                "role": "user",
                "content": (
                    "工具真实执行结果：\n"
                    + tool_message(result.to_payload())
                    + "\n请基于该结果，用自然的课堂语言给出最终发言正文。"
                    "只输出正文，不要输出 JSON，不要编造工具未返回的数据。"
                ),
            },
        ]
        tool_meta = {
            "tool": name,
            "ok": result.ok,
            "error": result.error,
            "duration_ms": result.duration_ms,
        }
        max_tokens = self._output_tokens(profile)
        plan = plan_model_call(
            spent_tokens=update["prompt_tokens"] + update["completion_tokens"],
            prompt_tokens=estimate_messages_tokens(followup),
            requested_tokens=max_tokens,
            budget=settings.task_token_budget,
        )
        if not plan.allowed:
            # 预算不足时不再发起模型调用，直接回传真实工具结果，避免编造
            content = (
                f"工具 {name} 的真实返回："
                + tool_message(result.to_payload())
            )
            return (
                {
                    **decision,
                    "action": "RESPOND",
                    "content": content[:MAX_CONTENT_CHARS],
                    "receiver": None,
                },
                (0, 0),
                {**tool_meta, "summary_skipped": "token_budget"},
            )
        provider = model_registry.get(
            model=profile.runtime.model,
            temperature=profile.runtime.temperature,
            max_tokens=max_tokens,
        )
        response = await provider.complete(
            followup,
            max_tokens=plan.max_tokens,
            temperature=profile.runtime.temperature,
        )
        content = response.content.strip()
        if not content:
            raise ModelError("工具结果总结为空", kind="empty_response")
        decision = {
            **decision,
            "action": "RESPOND",
            "content": content[:self._content_limit()],
            "receiver": None,
        }
        return decision, (
            response.usage.prompt_tokens,
            response.usage.completion_tokens,
        ), tool_meta

    async def _wrap_up_turn(
        self,
        *,
        profile: AgentProfile,
        agent_id: str,
        state: DiscussionState,
        spent_tokens: int,
        materials: list[dict[str, Any]] | None = None,
    ) -> Command:
        """预算收尾：用紧凑 prompt 生成最终结论，而不是让讨论被硬截断。"""
        visible_materials = render_materials(materials or [], self.question)
        if visible_materials:
            published = await self._publish(agent_id=agent_id, message_type="conclusion",
                content=visible_materials[:self._content_limit()], receiver=None,
                decision={"action": "FINISH", "reason": "预算不足，直接交付已生成材料"},
                reply_to=None, extra={"material_fallback": True})
            return Command(goto=END, update={
                **{k: state.get(k, 0) for k in ("model_calls", "prompt_tokens", "completion_tokens", "delivery_repairs")},
                "tool_call_counts": state.get("tool_call_counts") or {},
                "tool_success_counts": state.get("tool_success_counts") or {},
                "stop_reason": "budget_material_delivery", "turn": state.get("turn", 0) + 1,
                "sent_count": state.get("sent_count", 0) + bool(published),
                "messages": [published] if published else [],
            })
        max_tokens = self._output_tokens(profile)
        # 收尾只带最近讨论与本人分工，避免完整 System Prompt 与工具 schema 挤占预算
        transcript, _aliases = self._transcript((state.get("messages") or [])[-6:])
        focus = "、".join(profile.capability.collaboration_focus) or "最终结论"
        wrap_messages = [
            {
                "role": "system",
                "content": (
                    f"你是{profile.name}（{profile.role_label}）。"
                    "现在只需收尾，不调用工具，不冒充其他参与者。"
                    + SYNTHESIS_INSTRUCTIONS + "\n" + response_guidance(self.question, style=self.response_style)
                ),
            },
            {
                "role": "user",
                "content": (
                    f"## 用户问题\n{self.question}\n\n"
                    f"## 近期讨论\n{transcript}\n\n"
                    f"## 你的分工\n{focus}\n\n"
                    "预算即将用尽，请只输出一个 JSON 对象："
                    '{"action":"FINISH","content":"..."}。'
                    "content 概括你负责部分的最终结论，区分「已达成共识 / 仍有分歧」，"
                    "并保留观点归属。"
                ),
            },
        ]
        plan = plan_model_call(
            spent_tokens=spent_tokens,
            prompt_tokens=estimate_messages_tokens(wrap_messages),
            requested_tokens=max_tokens,
            budget=settings.task_token_budget,
        )
        if not plan.allowed:
            return Command(goto=END, update={"stop_reason": "token_budget"})
        provider = model_registry.get(
            model=profile.runtime.model,
            temperature=profile.runtime.temperature,
            max_tokens=max_tokens,
        )
        try:
            response = await provider.complete(
                wrap_messages,
                response_format={"type": "json_object"},
                max_tokens=plan.max_tokens,
                temperature=profile.runtime.temperature,
            )
        except ModelError as exc:
            if exc.kind != "api_error":
                raise
            response = await provider.complete(
                wrap_messages,
                max_tokens=plan.max_tokens,
                temperature=profile.runtime.temperature,
            )
        decision = parse_decision(response.content, agent_id, self.participants)
        content = (decision.get("content") or response.content or "").strip()
        content = content[:self._content_limit()]
        turn = state.get("turn", 0) + 1
        update: dict[str, Any] = {
            "turn": turn,
            "model_calls": state.get("model_calls", 0) + 1,
            "prompt_tokens": state.get("prompt_tokens", 0) + response.usage.prompt_tokens,
            "completion_tokens": state.get("completion_tokens", 0)
            + response.usage.completion_tokens,
            "stop_reason": "budget_wrap_up",
        }
        finished = list(state.get("finished_agents") or [])
        if agent_id not in finished:
            finished.append(agent_id)
        update["finished_agents"] = finished
        if content:
            wrapped = {
                **decision,
                "action": "FINISH",
                "receiver": None,
                "content": content,
            }
            published = await self._publish(
                agent_id=agent_id,
                message_type="conclusion",
                content=content,
                receiver=None,
                decision=wrapped,
                reply_to=None,
                extra={"budget_wrap_up": True, "model": response.model},
            )
            if published is not None:
                update["messages"] = [published]
                update["sent_count"] = state.get("sent_count", 0) + 1
        update["actions"] = [
            {
                "agent": agent_id,
                "turn": turn,
                "action": "FINISH",
                "receiver": None,
                "reason": "预算收尾：生成最终结论",
            }
        ]
        await self._emit_status(agent_id, "completed", "已完成预算收尾")
        await event_broker.emit(
            "agent_completed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=agent_id,
            payload={"status": "completed", "budget_wrap_up": True},
        )
        return Command(goto=END, update=update)

    async def _emit_plan_skips(self) -> None:
        """计划外参与者本轮不发言：只发内部审计事件，不下发前端。"""
        planned = set(self._plan_sequence)
        plan_id = (self.teaching_plan or {}).get("plan_id")
        for agent_id in self.participants:
            if agent_id in planned:
                continue
            await event_broker.emit(
                "agent_skipped",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={"reason": "not_in_plan", "plan_id": plan_id},
            )

    async def _persist_quality_report(self, report: dict[str, Any]) -> None:
        try:
            async with SessionLocal() as session:
                task = await session.get(TaskExecution, self.task_id)
                if task is None:
                    return
                task.quality_report = report
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - 审计写入失败不影响任务
            logger.warning("质量报告写入失败：task=%s error=%s", self.task_id, exc)

    async def _finalize(self, state: DiscussionState) -> Command:
        """质量检查 + 必要时的最终答案整合；失败不伪造结论。"""
        if 'publication_evidence' in state:
            self._publication_evidence = list(state['publication_evidence'])
        if state.get("finalized"):
            return Command(
                goto=END, update={"stop_reason": state.get("stop_reason") or "finish"}
            )
        update: dict[str, Any] = {
            "finalized": True,
            "stop_reason": state.get("stop_reason") or "finish",
        }
        plan = self.teaching_plan
        if not plan:
            return Command(goto=END, update=update)

        round_messages = [
            item
            for item in state.get("messages") or []
            if str(item.get("task_id") or "") == self.task_id
        ]
        report = run_quality_checks(
            checks=list(plan.get("quality_checks") or []),
            plan=plan,
            messages=round_messages,
            available_pages=self.classroom_available_pages,
        )
        update["quality_report"] = report
        await self._persist_quality_report(report)
        await event_broker.emit(
            "quality_check_completed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            payload={
                "plan_id": report["plan_id"],
                "checks": [
                    {"check": item["check"], "status": item["status"]}
                    for item in report["checks"]
                ],
                "issue_count": report["issue_count"],
            },
        )

        speakers = [
            item
            for item in round_messages
            if item.get("sender_type") == "agent" and item.get("sender_agent_id")
        ]
        synthesis = plan.get("synthesis") or {}
        if self.collaborate and synthesis.get("required") and len({item["sender_agent_id"] for item in speakers}) >= 2:
            await self._synthesize(state, plan, speakers, update)
        return Command(goto=END, update=update)

    async def _synthesize(
        self,
        state: DiscussionState,
        plan: dict[str, Any],
        speakers: list[dict[str, Any]],
        update: dict[str, Any],
    ) -> None:
        if state.get("model_calls", 0) >= settings.task_max_model_calls:
            await event_broker.emit("synthesis_failed", conversation_id=self.conversation_id,
                task_id=self.task_id, payload={"reason": "max_model_calls"})
            return
        synthesis = plan.get("synthesis") or {}
        agent_id = synthesis.get("agent_id")
        if agent_id not in self.participants:
            agent_id = speakers[-1]["sender_agent_id"] if speakers else None
        if agent_id not in self.participants:
            await event_broker.emit(
                "synthesis_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                payload={"reason": "invalid_synthesizer"},
            )
            return

        profile = registry.get(agent_id)
        lines: list[str] = []
        for message in speakers[-6:]:
            sender = message.get("sender_agent_id")
            who = self._names.get(sender, sender or "参与者")
            content = str(message.get("content") or "").strip()[:ARTIFACT_CHARS]
            lines.append(
                f"[{message.get('id')}] {who}（{message.get('message_type')}）：{content}"
            )
        prompt: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    f"你是{profile.name}（{profile.role_label}）。现在负责整合本轮课堂讨论。"
                    "只能使用给出的真实发言，不得引入新事实、新数据或新来源。"
                    + SYNTHESIS_INSTRUCTIONS + "\n" + response_guidance(self.question, style=self.response_style)
                    + '\n' + routing_guidance(self.task_route)
                ),
            },
            {
                "role": "user",
                "content": (
                    f"## 用户问题\n{self.question}\n\n"
                    f"## 教学计划\n问题类型：{plan.get('problem_type')}；"
                    f"深度：{plan.get('depth')}；目标：{plan.get('teaching_goal')}\n\n"
                    f"## 本轮真实发言\n" + "\n".join(lines) + "\n\n"
                    + '## 本次已实际取得的课程证据\n' + tool_message({'course_evidence':self._publication_evidence}) + '\n\n'
                    +
                    "请只输出一个 JSON 对象：{\"content\":\"...\"}。"
                    "content 优先给出修正后的最终答案，保留有依据的纠错及其归属；"
                    "有分歧或已解决的分歧须如实说明，不能宣称原先完全一致。"
                    "不要输出 JSON 以外的内容。"
                ),
            },
        ]
        max_tokens = self._output_tokens(profile)
        spent = state.get("prompt_tokens", 0) + state.get("completion_tokens", 0)
        plan_call = plan_model_call(
            spent_tokens=spent,
            prompt_tokens=estimate_messages_tokens(prompt),
            requested_tokens=max_tokens,
            budget=settings.task_token_budget,
        )
        if not plan_call.allowed:
            await event_broker.emit(
                "synthesis_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={"reason": "token_budget"},
            )
            return

        provider = model_registry.get(
            model=profile.runtime.model,
            temperature=profile.runtime.temperature,
            max_tokens=max_tokens,
        )
        try:
            response = await provider.complete(
                prompt,
                response_format={"type": "json_object"},
                max_tokens=plan_call.max_tokens,
                temperature=profile.runtime.temperature,
            )
        except ModelError as exc:
            if exc.kind != "api_error":
                await event_broker.emit(
                    "synthesis_failed",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=agent_id,
                    payload={"reason": exc.kind},
                )
                return
            try:
                response = await provider.complete(
                    prompt,
                    max_tokens=plan_call.max_tokens,
                    temperature=profile.runtime.temperature,
                )
            except Exception as retry_exc:  # noqa: BLE001 - 整合失败不伪造结论
                await event_broker.emit(
                    "synthesis_failed",
                    conversation_id=self.conversation_id,
                    task_id=self.task_id,
                    agent_id=agent_id,
                    payload={"reason": type(retry_exc).__name__},
                )
                return
        except Exception as exc:  # noqa: BLE001 - 整合失败不伪造结论
            await event_broker.emit(
                "synthesis_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={"reason": type(exc).__name__},
            )
            return

        raw = response.content.strip()
        payload = _extract_json(raw) or {}
        content = str(payload.get("content") or raw).strip()
        update["model_calls"] = state.get("model_calls", 0) + 1
        update["prompt_tokens"] = state.get("prompt_tokens", 0) + response.usage.prompt_tokens
        update["completion_tokens"] = (
            state.get("completion_tokens", 0) + response.usage.completion_tokens
        )
        if not content:
            await event_broker.emit(
                "synthesis_failed",
                conversation_id=self.conversation_id,
                task_id=self.task_id,
                agent_id=agent_id,
                payload={"reason": "empty_content"},
            )
            return

        sources = [str(item.get("id")) for item in speakers if item.get("id")]
        published = await self._publish(
            agent_id=agent_id,
            message_type="conclusion",
            content=content,
            receiver=None,
            decision={"action": "FINISH", "reason": "最终答案整合", "fallback": False},
            reply_to=None,
            extra={"synthesis": True, "sources": sources},
        )
        if published is None:
            return
        update["messages"] = [published]
        update["sent_count"] = state.get("sent_count", 0) + 1
        await event_broker.emit(
            "synthesis_completed",
            conversation_id=self.conversation_id,
            task_id=self.task_id,
            agent_id=agent_id,
            payload={"message_id": published["id"], "sources": sources},
        )

    async def run(self, resume: bool = False) -> DiscussionResult:
        if self._plan_sequence and not resume:
            await self._emit_plan_skips()
        history = await message_bus.history(self.conversation_id, limit=30)
        initial: DiscussionState = {
            "question": self.question,
            "messages": history,
            "actions": [],
            "turn": 0,
            "model_calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "sent_count": 0,
            "spoken_counts": {},
            "finished_agents": [],
            "passed_agents": [],
            "tool_call_counts": {},
            "tool_success_counts": {},
            "consecutive_waits": 0,
            "open_disputes": [],
            "resolved_disputes": 0,
            "active_agent": "",
            "stop_reason": "",
            "started_at": time.monotonic(),
            "quality_report": {},
            "finalized": False,
        }
        graph = self.build_graph()
        config = {
            "recursion_limit": 60,
            "configurable": {"thread_id": f"task:{self.task_id}"},
        }
        if resume and memory_runtime.checkpointer is not None:
            snapshot = await graph.aget_state(config)
            initial = None if snapshot.values else initial
        final = await graph.ainvoke(initial, config)
        return DiscussionResult(
            turns=final.get("turn", 0),
            sent_messages=final.get("sent_count", 0),
            model_calls=final.get("model_calls", 0),
            prompt_tokens=final.get("prompt_tokens", 0),
            completion_tokens=final.get("completion_tokens", 0),
            stop_reason=final.get("stop_reason") or "finish",
            actions=final.get("actions") or [],
            open_disputes=len(final.get("open_disputes") or []),
            resolved_disputes=final.get("resolved_disputes", 0),
            quality_report=final.get("quality_report") or {},
        )
