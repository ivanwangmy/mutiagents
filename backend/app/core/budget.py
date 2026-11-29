from __future__ import annotations

from dataclasses import dataclass

# 预算预检的固定余量，覆盖消息封装、工具结果回填等未计入估算的开销
DEFAULT_SAFETY_TOKENS = 200
# 低于该输出预算时不再发起模型调用，避免生成被截断的空回答
MIN_OUTPUT_TOKENS = 120


@dataclass(slots=True)
class CallPlan:
    """一次模型调用前的预算计划。"""

    allowed: bool
    max_tokens: int
    available: int
    reason: str | None = None


def plan_model_call(
    *,
    spent_tokens: int,
    prompt_tokens: int,
    requested_tokens: int,
    budget: int,
    safety_tokens: int = DEFAULT_SAFETY_TOKENS,
    min_output_tokens: int = MIN_OUTPUT_TOKENS,
) -> CallPlan:
    """在调用前计算本次可用输出预算。

    规则：
    - 先扣除已花费 token、预计 prompt token 与安全余量；
    - 剩余不足最小输出预算时拒绝调用，避免产生被截断的空回答；
    - 剩余不足以满足请求时收缩 max_tokens，保证不突破总预算。
    """
    remaining = budget - spent_tokens - prompt_tokens - safety_tokens
    if remaining < min_output_tokens:
        return CallPlan(
            allowed=False,
            max_tokens=0,
            available=max(remaining, 0),
            reason=(
                f"剩余预算约 {max(remaining, 0)} tokens，"
                f"低于最小输出预算 {min_output_tokens}"
            ),
        )
    max_tokens = min(requested_tokens, remaining)
    reason = None
    if max_tokens < requested_tokens:
        reason = f"输出上限按预算收缩为 {max_tokens} tokens"
    return CallPlan(allowed=True, max_tokens=max_tokens, available=remaining, reason=reason)


def needs_wrap_up(
    *,
    remaining_tokens: int,
    prompt_tokens: int,
    reserve_tokens: int,
    safety_tokens: int = DEFAULT_SAFETY_TOKENS,
    min_output_tokens: int = MIN_OUTPUT_TOKENS,
) -> bool:
    """判断本轮是否应提前进入收尾，为最终结论预留预算。

    若「剩余预算 - 本轮预计 prompt - 安全余量」不足以覆盖
    「最小输出 + 最终回答预留」，继续正常讨论会挤占收尾预算，
    应先用一次短调用生成结论，而不是让讨论被硬截断。
    """
    available = remaining_tokens - prompt_tokens - safety_tokens
    return available < min_output_tokens + reserve_tokens

