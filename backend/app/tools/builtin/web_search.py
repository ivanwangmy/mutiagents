from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from app.tools.base import ToolDefinition
from app.tools.builtin.web_common import (
    WebAccessError,
    domain_of,
    fetch,
)

SEARCH_ENDPOINT = "https://html.duckduckgo.com/html/"
ARXIV_ENDPOINT = "https://export.arxiv.org/api/query"
SO360_ENDPOINT = "https://www.so.com/s"
ATOM_NS = "{http://www.w3.org/2005/Atom}"
MAX_QUERIES = 3
MAX_TOTAL_RESULTS = 10
_RESEARCH_HINTS = re.compile(
    r"(?i)\b(paper|papers|survey|research|study|arxiv|rag|llm|agent|model|benchmark)\b"
    r"|研究|论文|综述|模型|算法"
)
_CJK = re.compile(r"[\u4e00-\u9fff]")
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


def _normalize_url(href: str) -> str:
    url = (href or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if host.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return target[0]
    return url


class DuckDuckGoParser(HTMLParser):
    """从 DuckDuckGo HTML 结果页提取标题、链接、摘要与时间。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[dict[str, Any]] = []
        self._state: str | None = None
        self._depth = 0
        self._buffer: list[str] = []
        self._href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = (dict(attrs).get("class") or "").split()
        if self._state is None:
            if tag == "a" and "result__a" in classes:
                self._begin("title", dict(attrs).get("href"))
            elif "result__snippet" in classes:
                self._begin("snippet", None)
            elif "result__timestamp" in classes:
                self._begin("timestamp", None)
            return
        if tag not in _VOID_TAGS:
            self._depth += 1

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        # 自闭合标签不改变捕获状态
        return

    def handle_endtag(self, tag: str) -> None:
        if self._state is None:
            return
        self._depth -= 1
        if self._depth <= 0:
            self._finish()

    def handle_data(self, data: str) -> None:
        if self._state is not None:
            self._buffer.append(data)

    def _begin(self, state: str, href: str | None) -> None:
        self._state = state
        self._depth = 1
        self._buffer = []
        self._href = href

    def _finish(self) -> None:
        text = " ".join("".join(self._buffer).split())
        if self._state == "title" and text:
            self.results.append(
                {
                    "title": text,
                    "url": _normalize_url(self._href or ""),
                    "snippet": "",
                    "published_at": None,
                }
            )
        elif self._state == "snippet" and self.results:
            self.results[-1]["snippet"] = text
        elif self._state == "timestamp" and self.results:
            self.results[-1]["published_at"] = text or None
        self._state = None
        self._depth = 0
        self._buffer = []
        self._href = None


def parse_duckduckgo_html(html: str) -> list[dict[str, Any]]:
    parser = DuckDuckGoParser()
    parser.feed(html)
    parser.close()
    return [item for item in parser.results if item["url"] and item["title"]]


def parse_arxiv_atom(xml_text: str) -> list[dict[str, Any]]:
    """解析 arXiv Atom 响应，返回真实论文标题、摘要、链接与提交时间。"""
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for entry in root.findall(f"{ATOM_NS}entry"):
        title = " ".join((entry.findtext(f"{ATOM_NS}title") or "").split())
        summary = " ".join((entry.findtext(f"{ATOM_NS}summary") or "").split())
        link = (entry.findtext(f"{ATOM_NS}id") or "").strip()
        published = (entry.findtext(f"{ATOM_NS}published") or "").strip()
        if not title or not link.startswith("http"):
            continue
        items.append(
            {
                "title": title,
                "url": link.replace("http://", "https://", 1),
                "snippet": summary,
                "published_at": published[:10] or None,
            }
        )
    return items


async def _search_arxiv(query: str, limit: int) -> list[dict[str, Any]]:
    terms = [term for term in re.split(r"\s+", query.strip()) if term][:6]
    search_query = " AND ".join(f"all:{term}" for term in terms) if terms else query
    params = {
        "search_query": search_query,
        "start": 0,
        "max_results": limit,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    page = await fetch(
        f"{ARXIV_ENDPOINT}?{urlencode(params)}",
        timeout=25.0,
        max_bytes=1024 * 1024,
    )
    return parse_arxiv_atom(page.text)


_SO360_BLOCK = re.compile(r'<li class="res-list"[^>]*>(.*?)</li>', re.S)
_SO360_TITLE = re.compile(r"<h3[^>]*res-title[^>]*>(.*?)</h3>", re.S)
_SO360_DESC = re.compile(r'<p[^>]*res-desc[^>]*>(.*?)</p>', re.S)
_SO360_URL = re.compile(r'data-mdurl="([^"]+)"')
_TAG = re.compile(r"<[^>]+>")


def parse_so360_html(html: str) -> list[dict[str, Any]]:
    """解析 360 搜索结果页，提取真实跳转地址（data-mdurl）与摘要。"""
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for block in _SO360_BLOCK.findall(html):
        match = _SO360_URL.search(block)
        if not match:
            continue
        url = unescape(match.group(1)).strip()
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        heading = _SO360_TITLE.search(block)
        if not heading:
            continue
        title = " ".join(_TAG.sub("", heading.group(1)).split())
        if not title:
            continue
        description = _SO360_DESC.search(block)
        snippet = (
            " ".join(_TAG.sub("", description.group(1)).split()) if description else ""
        )
        seen.add(url)
        items.append(
            {"title": title, "url": url, "snippet": snippet, "published_at": None}
        )
    return items


async def _search_so360(query: str, limit: int) -> list[dict[str, Any]]:
    page = await fetch(
        f"{SO360_ENDPOINT}?{urlencode({'q': query})}",
        timeout=15.0,
        max_bytes=2 * 1024 * 1024,
    )
    return parse_so360_html(page.text)[:limit]


def _normalize_queries(arguments: dict[str, Any]) -> list[str]:
    raw = arguments.get("queries")
    if raw is not None and not isinstance(raw, list):
        raise ValueError("queries 必须是字符串数组")
    candidates: list[str] = []
    if isinstance(raw, list):
        candidates.extend(str(item) for item in raw)
    single = arguments.get("query")
    if single is not None:
        if not isinstance(single, str):
            raise ValueError("query 必须是字符串")
        candidates.append(single)
    queries: list[str] = []
    for item in candidates:
        text = " ".join(item.split())
        if text and text not in queries:
            queries.append(text)
    if not queries:
        raise ValueError("请至少提供一个搜索关键词（query 或 queries）")
    if len(queries) > MAX_QUERIES:
        raise ValueError(f"一次最多支持 {MAX_QUERIES} 个关键词")
    return queries


async def web_search(arguments: dict[str, Any]) -> dict[str, Any]:
    queries = _normalize_queries(arguments)
    max_results = arguments.get("max_results", 5)
    if isinstance(max_results, bool) or not isinstance(max_results, int):
        raise ValueError("max_results 必须是整数")
    if not 1 <= max_results <= 10:
        raise ValueError("max_results 必须在 1 到 10 之间")

    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    truncated = False

    for query in queries:
        try:
            page = await fetch(
                SEARCH_ENDPOINT,
                method="POST",
                data={"q": query},
                timeout=15.0,
                max_bytes=2 * 1024 * 1024,
                headers={"Referer": "https://duckduckgo.com/"},
            )
        except WebAccessError as exc:
            errors.append({"query": query, "error": str(exc)})
            continue

        text = page.text
        if page.status_code == 202 or "anomaly-modal" in text or "bots use DuckDuckGo too" in text:
            errors.append(
                {"query": query, "error": "搜索服务检测到自动访问并限制了本次查询"}
            )
            continue

        parsed = parse_duckduckgo_html(text)
        taken = 0
        for item in parsed:
            if taken >= max_results or len(results) >= MAX_TOTAL_RESULTS:
                truncated = True
                break
            if item["url"] in seen_urls:
                continue
            seen_urls.add(item["url"])
            results.append(
                {
                    "query": query,
                    "title": item["title"],
                    "url": item["url"],
                    "snippet": item["snippet"],
                    "source": domain_of(item["url"]),
                    "published_at": item["published_at"],
                }
            )
            taken += 1

    ddg_count = len(results)

    # DuckDuckGo 对自动化访问会按 IP 限流（202 + anomaly 页面）。
    # 主引擎没有结果的查询，回退到 arXiv（研究类）/ 360 搜索，返回的仍是
    # 真实可访问链接，并在 engine 字段中如实标注来源。
    fallback_engines: set[str] = set()
    if len(results) < MAX_TOTAL_RESULTS:
        covered = {item["query"] for item in results}
        for query in [item for item in queries if item not in covered]:
            if len(results) >= MAX_TOTAL_RESULTS:
                truncated = True
                break
            providers: list[tuple[str, Any]] = [("so360", _search_so360)]
            if _RESEARCH_HINTS.search(query) and not _CJK.search(query):
                providers.insert(0, ("arxiv", _search_arxiv))
            for engine, search_fn in providers:
                try:
                    items = await search_fn(query, max_results)
                except (WebAccessError, ValueError, ET.ParseError) as exc:
                    errors.append(
                        {"query": query, "engine": engine, "error": str(exc)}
                    )
                    continue
                if items:
                    fallback_engines.add(engine)
                for item in items:
                    if len(results) >= MAX_TOTAL_RESULTS:
                        truncated = True
                        break
                    if item["url"] in seen_urls:
                        continue
                    seen_urls.add(item["url"])
                    results.append(
                        {
                            "query": query,
                            "title": item["title"],
                            "url": item["url"],
                            "snippet": item["snippet"],
                            "source": domain_of(item["url"]),
                            "published_at": item.get("published_at"),
                        }
                    )

    if errors and not results:
        detail = "；".join(
            f"{item['query']}: {item['error']}" for item in errors
        )
        raise WebAccessError(f"搜索失败，未获取到任何结果。{detail}")

    by_source: dict[str, int] = {}
    for item in results:
        by_source[item["source"]] = by_source.get(item["source"], 0) + 1

    engines = ["duckduckgo"] if ddg_count else []
    engines.extend(sorted(fallback_engines))
    note = (
        "结果来自实时网络检索；摘要为来源原文，未经过事实核验，引用前应打开原始链接确认。"
    )
    if fallback_engines:
        note += " 主搜索引擎受限时已回退到 arXiv / 360 搜索。"

    return {
        "engine": "+".join(engines) or "duckduckgo",
        "queries": queries,
        "count": len(results),
        "no_results": not results,
        "results": results,
        "by_source": by_source,
        "truncated": truncated,
        "errors": errors,
        "note": note,
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="web_search",
        description=(
            "真实网络搜索（DuckDuckGo，受限时回退 arXiv / 360 搜索）。支持单个或多个关键词，"
            "返回标题、摘要、来源域名、发布时间与链接，并按来源统计。搜索失败或无结果时如实返回，不伪造结果。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "单个搜索关键词"},
                "queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": f"多个搜索关键词，最多 {MAX_QUERIES} 个",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "default": 5,
                    "description": "每个关键词返回的结果上限",
                },
            },
            "additionalProperties": False,
        },
        handler=web_search,
        timeout_seconds=55.0,
        category="web",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["search", "web", "information_retrieval"],
    )
