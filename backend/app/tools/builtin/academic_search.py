from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from app.tools.base import ToolDefinition
from app.tools.builtin.web_common import WebAccessError

CROSSREF_ENDPOINT = "https://api.crossref.org/works"
ARXIV_ENDPOINT = "https://export.arxiv.org/api/query"
API_HEADERS = {
    "User-Agent": "AI-Classroom-Agent/1.0 (mailto:edu@example.com)",
    "Accept": "application/json, application/atom+xml;q=0.9, */*;q=0.5",
}
SOURCES = ("crossref", "arxiv")
_TAG = re.compile(r"<[^>]+>")
_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV = "{http://arxiv.org/schemas/atom}"


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = " ".join(str(item) for item in value)
    text = _TAG.sub(" ", str(value))
    return " ".join(text.replace("\n", " ").split())


def _year_of(parts: Any) -> int | None:
    try:
        return int(parts[0][0])
    except (TypeError, IndexError, ValueError):
        return None


def parse_crossref_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    message = payload.get("message") or {}
    items = message.get("items") or []
    results: list[dict[str, Any]] = []
    for item in items:
        title = _clean_text(item.get("title"))
        if not title:
            continue
        authors = []
        for author in item.get("author") or []:
            name = " ".join(
                part for part in (author.get("given"), author.get("family")) if part
            ) or author.get("name")
            if name:
                authors.append(name.strip())
        year = _year_of((item.get("issued") or item.get("published") or {}).get("date-parts"))
        doi = (item.get("DOI") or "").strip() or None
        url = item.get("URL") or (f"https://doi.org/{doi}" if doi else None)
        abstract = _clean_text(item.get("abstract"))
        if abstract.lower().startswith("abstract"):
            abstract = abstract[len("abstract") :].lstrip(" :：")
        results.append(
            {
                "title": title,
                "authors": authors,
                "year": year,
                "doi": doi,
                "url": url,
                "abstract": abstract,
                "venue": _clean_text(item.get("container-title")),
                "type": item.get("type") or "journal-article",
                "source": "crossref",
            }
        )
    return results


def parse_arxiv_feed(xml_text: str) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise WebAccessError(f"arXiv 返回内容无法解析：{exc}") from exc
    results: list[dict[str, Any]] = []
    for entry in root.findall(f"{_ATOM}entry"):
        title = _clean_text(entry.findtext(f"{_ATOM}title"))
        if not title:
            continue
        url = None
        for link in entry.findall(f"{_ATOM}link"):
            if link.get("rel") == "alternate" and link.get("href"):
                url = link.get("href")
                break
        if not url:
            entry_id = entry.findtext(f"{_ATOM}id") or ""
            url = entry_id.replace("http://", "https://") or None
        authors = [
            _clean_text(node.findtext(f"{_ATOM}name"))
            for node in entry.findall(f"{_ATOM}author")
        ]
        published = entry.findtext(f"{_ATOM}published") or entry.findtext(
            f"{_ATOM}updated"
        )
        year = None
        if published and len(published) >= 4 and published[:4].isdigit():
            year = int(published[:4])
        doi = (entry.findtext(f"{_ARXIV}doi") or "").strip() or None
        results.append(
            {
                "title": title,
                "authors": [name for name in authors if name],
                "year": year,
                "doi": doi,
                "url": url,
                "abstract": _clean_text(entry.findtext(f"{_ATOM}summary")),
                "venue": "arXiv",
                "type": "preprint",
                "source": "arxiv",
            }
        )
    return results


def _title_key(title: str) -> str:
    return "".join(ch for ch in title.lower() if ch.isalnum())


async def _search_crossref(
    query: str, limit: int, year_from: int | None
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "query": query,
        "rows": max(1, min(limit, 20)),
        "select": (
            "DOI,title,author,issued,published,abstract,URL,type,container-title"
        ),
    }
    if year_from:
        params["filter"] = f"from-pub-date:{year_from}-01-01"
    response = None
    async with httpx.AsyncClient(timeout=20.0, headers=API_HEADERS) as client:
        response = await client.get(CROSSREF_ENDPOINT, params=params)
    if response.status_code != 200:
        raise WebAccessError(f"Crossref 检索失败：HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise WebAccessError(f"Crossref 返回内容不是合法 JSON：{exc}") from exc
    return parse_crossref_items(payload)


async def _search_arxiv(query: str, limit: int) -> list[dict[str, Any]]:
    tokens = [token for token in query.split() if token]
    search_query = " AND ".join(f"all:{token}" for token in tokens) or f'all:{query}'
    async with httpx.AsyncClient(timeout=20.0, headers=API_HEADERS) as client:
        response = await client.get(
            ARXIV_ENDPOINT,
            params={
                "search_query": search_query,
                "start": 0,
                "max_results": max(1, min(limit, 20)),
                "sortBy": "relevance",
            },
        )
    if response.status_code != 200:
        raise WebAccessError(f"arXiv 检索失败：HTTP {response.status_code}")
    return parse_arxiv_feed(response.text)


async def academic_search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query 必须是非空字符串")
    query = " ".join(query.split())

    max_results = arguments.get("max_results", 5)
    if isinstance(max_results, bool) or not isinstance(max_results, int):
        raise ValueError("max_results 必须是整数")
    if not 1 <= max_results <= 10:
        raise ValueError("max_results 必须在 1 到 10 之间")

    year_from = arguments.get("year_from")
    if year_from is not None:
        if isinstance(year_from, bool) or not isinstance(year_from, int):
            raise ValueError("year_from 必须是整数年份")
        if not 1900 <= year_from <= 2100:
            raise ValueError("year_from 必须在 1900 到 2100 之间")

    raw_sources = arguments.get("sources") or list(SOURCES)
    if not isinstance(raw_sources, list) or not all(
        item in SOURCES for item in raw_sources
    ):
        raise ValueError(f"sources 只能取 {list(SOURCES)} 中的值")
    sources = [item for item in SOURCES if item in raw_sources]

    collected: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for source in sources:
        try:
            if source == "crossref":
                collected.extend(await _search_crossref(query, max_results, year_from))
            else:
                collected.extend(await _search_arxiv(query, max_results))
        except WebAccessError as exc:
            errors.append({"source": source, "error": str(exc)})
        except httpx.HTTPError as exc:
            errors.append(
                {"source": source, "error": f"{type(exc).__name__}: {exc}"}
            )

    if errors and len(errors) == len(sources):
        detail = "；".join(f"{item['source']}: {item['error']}" for item in errors)
        raise WebAccessError(f"学术检索全部来源失败。{detail}")

    merged: dict[str, dict[str, Any]] = {}
    for item in collected:
        if year_from and item.get("year") and item["year"] < year_from:
            continue
        key = item.get("doi") or _title_key(item["title"])
        existing = merged.get(key)
        if existing is None:
            item["sources"] = [item["source"]]
            merged[key] = item
            continue
        if item["source"] not in existing["sources"]:
            existing["sources"].append(item["source"])
        for field in ("abstract", "venue", "year", "doi", "url"):
            if not existing.get(field) and item.get(field):
                existing[field] = item[field]

    results = list(merged.values())[:max_results]
    by_source: dict[str, int] = {}
    for item in results:
        for name in item["sources"]:
            by_source[name] = by_source.get(name, 0) + 1

    return {
        "query": query,
        "count": len(results),
        "results": results,
        "by_source": by_source,
        "truncated": len(merged) > max_results,
        "errors": errors,
        "note": (
            "结果来自 Crossref 与 arXiv 的公开接口；摘要为数据库原文，"
            "引用前请用 DOI 或原文链接核对作者、年份与出处。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="academic_search",
        description=(
            "学术论文交叉检索：同一次查询同时检索 Crossref（期刊/会议/预印本元数据）"
            "与 arXiv（预印本），返回标题、作者、年份、摘要、DOI 与链接，并按来源合并去重。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或论文主题"},
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 5,
                    "description": "返回的论文数量上限",
                },
                "year_from": {
                    "type": "integer",
                    "minimum": 1900,
                    "maximum": 2100,
                    "description": "只返回该年份及之后的论文",
                },
                "sources": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(SOURCES)},
                    "description": "限定检索来源，默认同时检索 Crossref 与 arXiv",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        handler=academic_search,
        timeout_seconds=55.0,
        category="web",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["academic", "search", "crossref", "arxiv", "literature"],
    )
