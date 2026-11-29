"""DeepSeek DSML 工具调用兼容适配器。

部分 DeepSeek 模型在参数较长或含多行文本时，会把工具调用以 DSML 标记写进正文，
而不是返回结构化的 tool_calls。这里提供显式兼容解析，调用方必须标记
“非原生调用”（protocol=dsml_compat），不得伪装成原生 Function Calling。

解析器按标签顺序扫描，容忍：
- 标记前后的空格（如 ``<｜｜DSML｜｜ invoke ...>``）；
- 全角/半角竖线；
- 单引号或双引号属性；
- 属性顺序差异（name 不一定是第一个）；
- 流式输出被截断导致缺失闭合标签。
"""

from __future__ import annotations

import html
import json
import re

from app.model.base import ToolCallRequest

# 标记由全角竖线包裹，避免在源码中出现易被误识别的字面量
_PIPE = "\uff5c\uff5c"
_DSML_BODY = f"{_PIPE}DSML{_PIPE}"
_OPEN = "<" + _DSML_BODY

# 同时接受全角竖线（U+FF5C）和半角竖线，容忍标签内空白
_TAG_RE = re.compile(
    r"<\s*[｜|]{2}\s*DSML\s*[｜|]{2}\s*(?P<kind>invoke|parameter|tool_calls)\b"
    r"(?P<attrs>[^>]*)>",
    re.S,
)
# 闭合标签（parameter/invoke）不是起始标签，匹配后仅用于从参数值尾部剥离
_CLOSE_TAIL_RE = re.compile(
    r"(?:\s*</\s*[｜|]{2}\s*DSML\s*[｜|]{2}\s*(?:parameter|invoke|tool_calls)\s*>)+\s*$",
    re.S,
)
_ATTR_RE = re.compile(r"\b(?P<key>[A-Za-z_][\w-]*)\s*=\s*[\"'](?P<value>[^\"']*)[\"']")
_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_MAX_CALLS = 4

# 部分模型会把协议标记直接输出到正文；这些文本不能被当作最终回答
TOOL_PROTOCOL_MARKERS = (
    "<" + _DSML_BODY,
    "<|DSML|>",
    "<function_calls>",
    "</function_calls>",
)


def detect_tool_protocol_leak(text: str) -> bool:
    return any(marker in text for marker in TOOL_PROTOCOL_MARKERS)


def strip_protocol_leak(text: str) -> str:
    """返回第一个协议标记之前的正常文本。"""
    positions = [text.find(marker) for marker in TOOL_PROTOCOL_MARKERS if marker in text]
    return text[: min(positions)] if positions else text


def repair_dsml_calls(
    text: str, allowed_tools: set[str]
) -> tuple[str, list[ToolCallRequest]]:
    """尝试把泄漏的 DSML 调用修复为可执行调用。

    Returns:
        (安全正文, 调用列表)。未检测到泄漏、解析失败或工具未授权时返回原文与空列表，
        由调用方决定报错或重试，绝不把泄漏文本当作最终回答。
    """
    if not detect_tool_protocol_leak(text):
        return text, []
    calls = parse_dsml_tool_calls(text)
    if not calls or any(call.name not in allowed_tools for call in calls):
        return text, []
    return strip_protocol_leak(text), calls


def _attr(attrs: str, key: str) -> str | None:
    for match in _ATTR_RE.finditer(attrs):
        if match.group("key") == key:
            return match.group("value")
    return None


def _parse_value(attrs: str, raw: str):
    raw = _CLOSE_TAIL_RE.sub("", raw)
    if (_attr(attrs, "string") or "").strip().lower() == "true":
        return html.unescape(raw)
    decoded = html.unescape(raw).strip()
    try:
        return json.loads(decoded)
    except json.JSONDecodeError:
        return html.unescape(raw)


def _build_call(name: str, arguments: dict[str, object], index: int) -> ToolCallRequest:
    return ToolCallRequest(
        id=f"dsml_{index}",
        name=name,
        arguments=arguments,
        protocol="dsml_compat",
    )


def parse_dsml_tool_calls(text: str) -> list[ToolCallRequest]:
    """把正文中的 DSML 调用解析为 ToolCallRequest 列表；格式不合法时返回空列表。"""
    if "<" not in text:
        return []
    if _DSML_BODY not in text and "||DSML||" not in text:
        return []

    calls: list[ToolCallRequest] = []
    current: dict[str, object] | None = None
    pending: dict[str, object] | None = None

    def flush_param(end: int) -> None:
        nonlocal pending
        if pending is None:
            return
        if current is not None and pending["key"]:
            current["arguments"][pending["key"]] = _parse_value(  # type: ignore[index]
                str(pending["attrs"]), text[int(pending["start"]) : end]
            )
        pending = None

    def flush_invoke() -> bool:
        nonlocal current
        if current is None:
            return True
        name = str(current["name"])
        if name and _TOOL_NAME.match(name):
            calls.append(_build_call(name, current["arguments"], len(calls)))  # type: ignore[arg-type]
        current = None
        return len(calls) < _MAX_CALLS

    for tag in _TAG_RE.finditer(text):
        kind = tag.group("kind")
        attrs = tag.group("attrs") or ""
        flush_param(tag.start())
        if kind == "invoke":
            if not flush_invoke():
                break
            name = (_attr(attrs, "name") or "").strip()
            current = {"name": name, "arguments": {}}
        elif kind == "parameter" and current is not None:
            pending = {
                "key": (_attr(attrs, "name") or "").strip(),
                "attrs": attrs,
                "start": tag.end(),
            }
        # tool_calls 容器标签仅作分隔，不需要处理

    flush_param(len(text))
    flush_invoke()
    return calls
