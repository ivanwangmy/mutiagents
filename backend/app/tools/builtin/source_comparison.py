from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from app.tools.base import ToolDefinition

_HIGH_AUTHORITY_SUFFIX = (".gov", ".gov.cn", ".edu", ".edu.cn", ".ac.cn", ".mil")
_ACADEMIC_DOMAINS = (
    "doi.org",
    "arxiv.org",
    "nature.com",
    "science.org",
    "sciencedirect.com",
    "springer.com",
    "ieee.org",
    "acm.org",
    "pubmed.ncbi.nlm.nih.gov",
    "ssrn.com",
    "cnki.net",
)
_INSTITUTION_DOMAINS = (
    "who.int",
    "worldbank.org",
    "imf.org",
    "oecd.org",
    "stats.gov.cn",
    "un.org",
)
_LOW_CREDIBILITY_DOMAINS = (
    "weibo.com",
    "zhihu.com",
    "baijiahao.baidu.com",
    "tieba.baidu.com",
    "medium.com",
    "blogspot.com",
    "wordpress.com",
)
_OPINION_MARKERS = (
    "我认为",
    "笔者",
    "应该",
    "应当",
    "值得",
    "最好",
    "显然",
    "in my view",
    "we believe",
    "should",
    "better",
    "arguably",
)
_SPECULATION_MARKERS = (
    "可能",
    "或许",
    "也许",
    "预计",
    "推测",
    "大概",
    "有望",
    "或将",
    "may ",
    "might",
    "could",
    "likely",
    "perhaps",
    "predict",
)
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?\n])")
_UNIT_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(％|%|亿元|亿|万元|万|美元|million|billion)", re.IGNORECASE
)
_UNIT_ALIASES = {"％": "%", "亿元": "亿元", "万元": "万元"}


def _domain(url: str | None) -> str:
    if not url:
        return ""
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _sentences(content: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(content) if part.strip()]


def _classify(sentence: str) -> str:
    lowered = sentence.lower()
    if any(marker in lowered for marker in _SPECULATION_MARKERS):
        return "speculation"
    if any(marker in lowered for marker in _OPINION_MARKERS):
        return "opinion"
    return "statement"


def _year_of(published_at: str | None) -> int | None:
    if not published_at:
        return None
    match = re.search(r"(19|20)\d{2}", published_at)
    return int(match.group(0)) if match else None


def profile_source(index: int, source: dict[str, Any], current_year: int) -> dict[str, Any]:
    content = str(source.get("content") or "")
    domain = _domain(source.get("url"))
    sentences = _sentences(content)
    counts = {"statement": 0, "opinion": 0, "speculation": 0}
    examples: dict[str, list[str]] = {"opinion": [], "speculation": []}
    for sentence in sentences:
        kind = _classify(sentence)
        counts[kind] += 1
        if kind in examples and len(examples[kind]) < 3:
            examples[kind].append(sentence[:120])

    score = 40
    reasons: list[str] = []
    if domain:
        if domain.endswith(_HIGH_AUTHORITY_SUFFIX):
            score += 20
            reasons.append("政府/教育/学术机构域名")
        elif any(domain == item or domain.endswith("." + item) for item in _ACADEMIC_DOMAINS):
            score += 18
            reasons.append("学术出版或预印本平台")
        elif any(
            domain == item or domain.endswith("." + item) for item in _INSTITUTION_DOMAINS
        ):
            score += 15
            reasons.append("国际组织或官方统计机构")
        elif any(
            domain == item or domain.endswith("." + item)
            for item in _LOW_CREDIBILITY_DOMAINS
        ):
            score -= 20
            reasons.append("用户生成内容平台，需交叉验证")
    else:
        reasons.append("未提供链接，无法判断域名权威性")

    year = _year_of(source.get("published_at"))
    outdated = bool(year and current_year - year >= 3)
    if year:
        score += 8
        reasons.append(f"可确认发布年份 {year}")
        if outdated:
            score -= 12
            reasons.append(f"发布时间距今超过 3 年（{year}），结论可能已过时")
    else:
        reasons.append("缺少发布时间，时效性无法判断")

    if len(content) >= 500:
        score += 5
        reasons.append("正文信息量较充足")
    elif len(content) < 120:
        score -= 5
        reasons.append("正文过短，信息不足以支撑判断")

    score = max(0, min(95, score))
    level = "high" if score >= 75 else "medium" if score >= 55 else "low"
    return {
        "index": index,
        "title": str(source.get("title") or "").strip(),
        "url": source.get("url"),
        "domain": domain,
        "published_at": source.get("published_at"),
        "year": year,
        "outdated": outdated,
        "reliability": {"level": level, "score": score, "reasons": reasons},
        "sentence_stats": counts,
        "examples": examples,
    }


def _keywords(content: str, limit: int = 12) -> list[str]:
    tokens = re.findall(r"[\u4e00-\u9fa5]{2,6}|[A-Za-z]{3,}", content)
    stop = {
        "我们",
        "他们",
        "可以",
        "这个",
        "以及",
        "因为",
        "所以",
        "但是",
        "如果",
        "已经",
        "进行",
        "一个",
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
    }
    frequency: dict[str, int] = {}
    for token in tokens:
        lowered = token.lower()
        if lowered in stop:
            continue
        frequency[lowered] = frequency.get(lowered, 0) + 1
    ranked = sorted(frequency.items(), key=lambda pair: (-pair[1], pair[0]))
    return [word for word, _ in ranked[:limit]]


def _numeric_claims(content: str) -> dict[str, set[float]]:
    values: dict[str, set[float]] = {}
    for number, unit in _UNIT_PATTERN.findall(content):
        normalized = _UNIT_ALIASES.get(unit, unit.lower())
        values.setdefault(normalized, set()).add(float(number))
    return values


def _claim_conflicts(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    keys: set[str] = set()
    for source in sources:
        for claim in source.get("claims") or []:
            if isinstance(claim, dict) and claim.get("key"):
                keys.add(str(claim["key"]).strip())
    for key in sorted(keys):
        values = []
        for index, source in enumerate(sources):
            for claim in source.get("claims") or []:
                if isinstance(claim, dict) and str(claim.get("key", "")).strip() == key:
                    values.append(
                        {"source": index, "value": str(claim.get("value", "")).strip()}
                    )
        normalized = {item["value"].lower() for item in values}
        if len(normalized) > 1:
            conflicts.append({"key": key, "type": "claim", "values": values})
    return conflicts


def _numeric_conflicts(contents: list[str]) -> list[dict[str, Any]]:
    per_source = [_numeric_claims(text) for text in contents]
    units: set[str] = set().union(*per_source) if per_source else set()
    conflicts: list[dict[str, Any]] = []
    for unit in sorted(units):
        entries = [
            {"source": index, "values": sorted(values[unit])}
            for index, values in enumerate(per_source)
            if unit in values
        ]
        if len(entries) < 2:
            continue
        all_values = [value for entry in entries for value in entry["values"]]
        low, high = min(all_values), max(all_values)
        if high > 0 and (high - low) / high > 0.05:
            conflicts.append(
                {
                    "key": unit,
                    "type": "numeric",
                    "values": entries,
                    "range": {"min": low, "max": high},
                }
            )
    return conflicts


async def source_comparison(arguments: dict[str, Any]) -> dict[str, Any]:
    raw_sources = arguments.get("sources")
    if not isinstance(raw_sources, list):
        raise ValueError("sources 必须是数组")
    if not 2 <= len(raw_sources) <= 5:
        raise ValueError("sources 需要 2 到 5 个来源")
    for index, item in enumerate(raw_sources):
        if not isinstance(item, dict):
            raise ValueError(f"sources[{index}] 必须是对象")
        if not str(item.get("title") or "").strip():
            raise ValueError(f"sources[{index}] 缺少 title")
        if not str(item.get("content") or "").strip():
            raise ValueError(f"sources[{index}] 缺少 content")

    current_year = date.today().year
    profiles = [
        profile_source(index, item, current_year) for index, item in enumerate(raw_sources)
    ]
    contents = [str(item.get("content") or "") for item in raw_sources]
    keyword_sets = [set(_keywords(text)) for text in contents]
    shared = set.intersection(*keyword_sets) if keyword_sets else set()

    conflicts = _claim_conflicts(raw_sources) + _numeric_conflicts(contents)
    outdated = [item["index"] for item in profiles if item["outdated"]]
    highest = max(profiles, key=lambda item: item["reliability"]["score"])

    notes: list[str] = []
    if outdated:
        notes.append(f"来源 {outdated} 的发布时间较早，引用其结论前应确认是否有更新数据。")
    if conflicts:
        notes.append(
            "检测到多来源数值或声明不一致；差异可能来自统计口径、时间范围或样本，"
            "应回到原文核对，而不是直接判定某一方错误。"
        )
    else:
        notes.append("未检测到明显的数值冲突，但缺少冲突不等于结论正确。")
    notes.append(
        "可靠性评分为基于域名、发布时间和正文信息量的启发式结果，"
        "不构成对内容真实性的判定。"
    )

    return {
        "source_count": len(profiles),
        "sources": profiles,
        "shared_keywords": sorted(shared),
        "conflicts": conflicts,
        "outdated_sources": outdated,
        "most_reliable": {
            "index": highest["index"],
            "title": highest["title"],
            "score": highest["reliability"]["score"],
        },
        "comparison_notes": notes,
        "note": (
            "本工具只做确定性对比：域名与时间画像、句子类型粗分、数值与显式声明比对。"
            "句子被标记为 statement 仅表示未命中观点/推测词，不代表已被证实。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="source_comparison",
        description=(
            "对比 2-5 个网页或研究来源：给出域名权威性与时效性画像、共享关键词、"
            "数值/声明冲突、事实-观点-推测句子粗分，并标记可能过时的来源。"
            "只做确定性对比，不判定哪一方正确。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "sources": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 5,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "来源标题"},
                            "url": {"type": "string", "description": "来源链接"},
                            "content": {"type": "string", "description": "来源正文或摘要"},
                            "published_at": {
                                "type": "string",
                                "description": "发布时间，如 2024-05-01",
                            },
                            "claims": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "key": {"type": "string"},
                                        "value": {"type": "string"},
                                    },
                                    "required": ["key", "value"],
                                },
                                "description": "需要对比的显式声明，如市场规模、增长率",
                            },
                        },
                        "required": ["title", "content"],
                    },
                    "description": "待对比的来源列表",
                }
            },
            "required": ["sources"],
            "additionalProperties": False,
        },
        handler=source_comparison,
        timeout_seconds=10.0,
        category="web",
        risk_level="low",
        security_level="safe",
        tags=["comparison", "sources", "credibility", "fact_check"],
    )
