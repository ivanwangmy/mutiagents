from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import quote

import httpx

from app.tools.base import ToolDefinition
from app.tools.builtin.web_common import WebAccessError

CROSSREF_WORK = "https://api.crossref.org/works"
API_HEADERS = {
    "User-Agent": "AI-Classroom-Agent/1.0 (mailto:edu@example.com)",
    "Accept": "application/json",
}
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_TITLE_MATCH_THRESHOLD = 0.62


def _clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = " ".join(str(item) for item in value)
    return " ".join(_TAG.sub(" ", str(value)).replace("\n", " ").split())


def normalize_doi(raw: Any) -> str | None:
    text = _clean(raw)
    if not text:
        return None
    match = _DOI.search(text)
    return match.group(0).rstrip(".,;)") if match else None


def _title_tokens(title: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", title.lower()) if len(token) > 2}


def title_similarity(left: str, right: str) -> float:
    a = " ".join(re.findall(r"[a-z0-9]+", left.lower()))
    b = " ".join(re.findall(r"[a-z0-9]+", right.lower()))
    if not a or not b:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    ta, tb = _title_tokens(left), _title_tokens(right)
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return round(max(ratio, jaccard), 4)


def _surname(name: str) -> str:
    parts = [part for part in re.split(r"[\s,]+", name.strip()) if part]
    return parts[-1].lower() if parts else ""


def crossref_record(item: dict[str, Any]) -> dict[str, Any]:
    authors = []
    for author in item.get("author") or []:
        name = " ".join(
            part for part in (author.get("given"), author.get("family")) if part
        ) or author.get("name")
        if name:
            authors.append(name.strip())
    year = None
    date_parts = (item.get("issued") or item.get("published") or {}).get("date-parts")
    try:
        year = int(date_parts[0][0])
    except (TypeError, IndexError, ValueError):
        year = None
    doi = (item.get("DOI") or "").strip() or None
    return {
        "title": _clean(item.get("title")),
        "authors": authors,
        "year": year,
        "doi": doi,
        "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else None),
        "venue": _clean(item.get("container-title")),
        "type": item.get("type") or "journal-article",
    }


def compare_claim(
    record: dict[str, Any],
    *,
    title: str | None = None,
    authors: list[str] | None = None,
    year: int | None = None,
) -> dict[str, Any]:
    """把待核验信息与数据库记录逐字段比对，输出差异而不是直接判定真假。"""
    mismatches: list[dict[str, Any]] = []
    checked = ["doi"]
    similarity = None

    if title:
        checked.append("title")
        similarity = title_similarity(title, record["title"])
        if similarity < 0.85:
            mismatches.append(
                {
                    "field": "title",
                    "claimed": title,
                    "found": record["title"],
                    "detail": f"标题相似度 {similarity:.2f}",
                }
            )

    if authors:
        checked.append("authors")
        found_surnames = {_surname(name) for name in record["authors"] if _surname(name)}
        matched = [
            name for name in authors if _surname(name) and _surname(name) in found_surnames
        ]
        if not matched:
            mismatches.append(
                {
                    "field": "authors",
                    "claimed": authors,
                    "found": record["authors"],
                }
            )

    if year:
        checked.append("year")
        if record["year"] != year:
            mismatches.append(
                {"field": "year", "claimed": year, "found": record["year"]}
            )

    return {
        "checked_fields": checked,
        "title_similarity": similarity,
        "mismatches": mismatches,
    }


async def _get_doi_record(doi: str) -> dict[str, Any] | None:
    async with httpx.AsyncClient(timeout=20.0, headers=API_HEADERS) as client:
        response = await client.get(f"{CROSSREF_WORK}/{quote(doi, safe='/')}")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise WebAccessError(f"Crossref 查询失败：HTTP {response.status_code}")
    payload = response.json()
    item = payload.get("message")
    if not isinstance(item, dict):
        raise WebAccessError("Crossref 返回结构异常，缺少 message 字段")
    return crossref_record(item)


async def _search_candidates(title: str, limit: int = 5) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0, headers=API_HEADERS) as client:
        response = await client.get(
            CROSSREF_WORK,
            params={
                "query.bibliographic": title,
                "rows": limit,
                "select": "DOI,title,author,issued,URL,type,container-title",
            },
        )
    if response.status_code != 200:
        raise WebAccessError(f"Crossref 检索失败：HTTP {response.status_code}")
    items = (response.json().get("message") or {}).get("items") or []
    return [crossref_record(item) for item in items if item.get("title")]


async def citation_verification(arguments: dict[str, Any]) -> dict[str, Any]:
    doi = normalize_doi(arguments.get("doi"))
    raw_title = arguments.get("title")
    title = _clean(raw_title) if isinstance(raw_title, str) else ""
    authors = arguments.get("authors")
    if authors is not None and (
        not isinstance(authors, list) or not all(isinstance(item, str) for item in authors)
    ):
        raise ValueError("authors 必须是字符串数组")
    year = arguments.get("year")
    if year is not None:
        if isinstance(year, bool) or not isinstance(year, int):
            raise ValueError("year 必须是整数年份")
        if not 1500 <= year <= 2100:
            raise ValueError("year 必须在 1500 到 2100 之间")
    if not doi and not title:
        raise ValueError("请提供 doi 或 title 中的至少一项")

    claim = {"title": title or None, "authors": authors, "year": year}
    if doi:
        record = await _get_doi_record(doi)
        if record is None:
            return {
                "status": "not_found",
                "confidence": "high",
                "claim": claim,
                "doi_checked": doi,
                "record": None,
                "mismatches": [],
                "suggestions": [],
                "note": f"Crossref 中不存在 DOI {doi}，不能确认该文献真实存在。",
            }
        comparison = compare_claim(record, **claim)
        status = "mismatch" if comparison["mismatches"] else "verified"
        return {
            "status": status,
            "confidence": "high",
            "claim": claim,
            "doi_checked": doi,
            "record": record,
            "checked_fields": comparison["checked_fields"],
            "title_similarity": comparison["title_similarity"],
            "mismatches": comparison["mismatches"],
            "suggestions": [],
            "note": (
                "DOI 已在 Crossref 中真实存在；核验仅确认文献元数据与引用信息一致，"
                "不代表论文结论正确。"
            ),
        }

    candidates = await _search_candidates(title)
    if not candidates:
        return {
            "status": "not_found",
            "confidence": "medium",
            "claim": claim,
            "doi_checked": None,
            "record": None,
            "mismatches": [],
            "suggestions": [],
            "note": "Crossref 未检索到匹配标题的文献，不能确认该引用真实存在。",
        }

    scored = sorted(
        ((title_similarity(title, item["title"]), item) for item in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    best_score, best = scored[0]
    if best_score < _TITLE_MATCH_THRESHOLD:
        return {
            "status": "not_found",
            "confidence": "medium",
            "claim": claim,
            "doi_checked": None,
            "record": None,
            "mismatches": [],
            "suggestions": [
                {"title": item["title"], "doi": item["doi"], "year": item["year"]}
                for _, item in scored[:3]
            ],
            "note": (
                f"最接近的候选标题相似度仅 {best_score:.2f}，低于可信阈值，"
                "不应把候选当作命中的文献。"
            ),
        }

    comparison = compare_claim(best, **claim)
    status = "mismatch" if comparison["mismatches"] else "verified"
    return {
        "status": status,
        "confidence": "high" if best_score >= 0.85 else "medium",
        "claim": claim,
        "doi_checked": None,
        "record": best,
        "checked_fields": comparison["checked_fields"],
        "title_similarity": best_score,
        "mismatches": comparison["mismatches"],
        "suggestions": [
            {"title": item["title"], "doi": item["doi"], "year": item["year"]}
            for _, item in scored[:3]
        ],
        "note": (
            "按标题检索得到的最接近记录；请结合 DOI 与原文进一步确认，"
            "标题相似不代表同一篇文献。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="citation_verification",
        description=(
            "核验论文引用是否真实存在：按 DOI 精确查询 Crossref，或按标题检索最接近记录，"
            "逐项比对标题、作者、年份并返回 verified/mismatch/not_found。"
            "只报告数据库中的真实记录，无法核实的信息明确标记，不编造文献。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "doi": {"type": "string", "description": "待核验的 DOI，可带 URL 前缀"},
                "title": {"type": "string", "description": "待核验的论文标题"},
                "authors": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "待核验的作者列表",
                },
                "year": {"type": "integer", "description": "待核验的发表年份"},
            },
            "additionalProperties": False,
        },
        handler=citation_verification,
        timeout_seconds=50.0,
        category="web",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["academic", "citation", "verification", "crossref"],
    )
