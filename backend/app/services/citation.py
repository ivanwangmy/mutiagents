"""课件引用校验：解析 [pN] 并校验是否落在快照可用页集合内。

课堂讨论中 Agent 发言必须只引用 ``available_pages`` 中的页码；否则该发言
被拒绝发布（不落库、不推送给前端），并发出 ``citation_rejected`` 事件。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_CITATION_RE = re.compile(r"\[\s*p\s*(\d+)\s*\]", re.IGNORECASE)


@dataclass(slots=True)
class CitationVerification:
    ok: bool
    attempted: list[int] = field(default_factory=list)
    available: list[int] = field(default_factory=list)
    invalid: list[int] = field(default_factory=list)
    reason: str = ""


def extract_citations(content: str) -> list[int]:
    """提取正文中所有 [pN] 引用的页码（保持出现顺序，不去重）。"""
    if not content:
        return []
    return [int(match.group(1)) for match in _CITATION_RE.finditer(content)]


def verify_citation(
    content: str, available_pages: set[int] | list[int] | tuple[int, ...] | None
) -> CitationVerification:
    attempted_all = extract_citations(content)
    attempted = sorted(set(attempted_all))
    available_set = set(available_pages or [])
    available = sorted(available_set)
    invalid = sorted({page for page in attempted if page not in available_set})
    if invalid:
        return CitationVerification(
            ok=False,
            attempted=attempted,
            available=available,
            invalid=invalid,
            reason="page_not_in_snapshot",
        )
    return CitationVerification(
        ok=True, attempted=attempted, available=available, invalid=[], reason=""
    )
