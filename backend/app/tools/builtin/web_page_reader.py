from __future__ import annotations

from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from app.tools.base import ToolDefinition
from app.tools.builtin.web_common import WebAccessError, fetch

_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "iframe",
    "svg",
    "form",
    "button",
    "template",
    "select",
}
_BLOCK_TAGS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "blockquote",
    "pre",
    "td",
    "th",
    "figcaption",
    "summary",
    "dt",
    "dd",
    "article",
    "section",
    "main",
}
_PUBLISH_KEYS = (
    "article:published_time",
    "og:published_time",
    "datepublished",
    "citation_publication_date",
    "publishdate",
    "pubdate",
    "parsely-pub-date",
    "sailthru.date",
    "dc.date.issued",
    "dc.date",
    "date",
)
_DESCRIPTION_KEYS = ("description", "og:description", "twitter:description")
_SITE_KEYS = ("og:site_name", "application-name")


def _clean(text: str) -> str:
    lines = []
    for line in text.replace("\u00a0", " ").replace("\r", "\n").split("\n"):
        collapsed = " ".join(line.split())
        if collapsed:
            lines.append(collapsed)
    return "\n\n".join(lines)


class ArticleParser(HTMLParser):
    """提取网页标题、发布时间、描述、正文段落与有用链接。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.site_name = ""
        self.published_at: str | None = None
        self.blocks: list[str] = []
        self.links: list[dict[str, str]] = []
        self._tag_stack: list[str] = []
        self._skip_depth = 0
        self._current: list[str] = []
        self._all_text: list[str] = []
        self._in_title = False
        self._in_head = False
        self._title_parts: list[str] = []
        self._link_href: str | None = None
        self._link_parts: list[str] = []
        self._link_depth = 0
        self._seen_links: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {key.lower(): (value or "") for key, value in attrs}
        if tag == "meta":
            self._read_meta(attributes)
        if tag == "time" and not self.published_at and attributes.get("datetime"):
            self.published_at = attributes["datetime"].strip()
        if tag == "title":
            self._in_title = True
        if tag == "head":
            self._in_head = True
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        if tag == "a" and self._skip_depth == 0:
            href = attributes.get("href", "").strip()
            if href:
                self._link_href = href
                self._link_parts = []
                self._link_depth = 1
        elif self._link_href is not None and tag not in {"br", "img", "hr", "meta", "link"}:
            self._link_depth += 1
        if self._skip_depth == 0 and tag in _BLOCK_TAGS:
            self._flush()
        self._tag_stack.append(tag)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attributes = {key.lower(): (value or "") for key, value in attrs}
        if tag == "meta":
            self._read_meta(attributes)

    def handle_endtag(self, tag: str) -> None:
        if self._tag_stack and tag in self._tag_stack:
            while self._tag_stack:
                if self._tag_stack.pop() == tag:
                    break
        if tag == "title":
            self._in_title = False
            self.title = " ".join("".join(self._title_parts).split())
        if tag == "head":
            self._in_head = False
        if tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        if self._link_href is not None:
            self._link_depth -= 1
            if self._link_depth <= 0 or tag == "a":
                self._flush_link()
        if self._skip_depth == 0 and tag in _BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self._title_parts.append(data)
        if self._in_head and not self._in_title:
            return
        if self._link_href is not None:
            self._link_parts.append(data)
        text = " ".join(data.split())
        if not text:
            return
        self._all_text.append(text)
        self._current.append(text)

    def _read_meta(self, attributes: dict[str, str]) -> None:
        key = (attributes.get("property") or attributes.get("name") or "").strip().lower()
        content = (attributes.get("content") or "").strip()
        if not key or not content:
            return
        if not self.published_at and key in _PUBLISH_KEYS:
            self.published_at = content
        elif not self.description and key in _DESCRIPTION_KEYS:
            self.description = content
        elif not self.site_name and key in _SITE_KEYS:
            self.site_name = content

    def _flush(self) -> None:
        text = " ".join(self._current).strip()
        self._current = []
        if text:
            self.blocks.append(text)

    def _flush_link(self) -> None:
        href = self._link_href or ""
        text = " ".join("".join(self._link_parts).split())
        self._link_href = None
        self._link_parts = []
        self._link_depth = 0
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            return
        if href not in self._seen_links:
            self._seen_links.add(href)
            self.links.append({"text": text, "href": href})

    def result_links(self, base_url: str, limit: int = 20) -> list[dict[str, str]]:
        items: list[dict[str, str]] = []
        for item in self.links:
            absolute = urljoin(base_url, item["href"])
            parsed = urlsplit(absolute)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                continue
            if absolute == base_url:
                continue
            items.append({"text": item["text"] or absolute, "url": absolute})
            if len(items) >= limit:
                break
        return items

    def body_text(self) -> str:
        text = _clean("\n\n".join(self.blocks))
        if len(text) >= 80:
            return text
        return _clean(" ".join(self._all_text))


def parse_article(html: str) -> ArticleParser:
    parser = ArticleParser()
    parser.feed(html)
    parser.close()
    return parser


async def web_page_reader(arguments: dict[str, Any]) -> dict[str, Any]:
    url = arguments.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url 必须是非空字符串")
    max_chars = arguments.get("max_chars", 3000)
    if isinstance(max_chars, bool) or not isinstance(max_chars, int):
        raise ValueError("max_chars 必须是整数")
    if not 500 <= max_chars <= 8000:
        raise ValueError("max_chars 必须在 500 到 8000 之间")
    include_links = arguments.get("include_links", True)
    if not isinstance(include_links, bool):
        raise ValueError("include_links 必须是布尔值")

    page = await fetch(url, timeout=15.0, max_bytes=2 * 1024 * 1024)
    content_type = page.content_type.lower()
    readable = (
        not content_type
        or "text/html" in content_type
        or "application/xhtml" in content_type
        or "text/plain" in content_type
    )
    if not readable:
        raise WebAccessError(
            f"该链接不是可读网页文本（Content-Type: {page.content_type}），"
            "请改用支持该格式的工具或换一个 HTML 链接。"
        )

    if "text/plain" in content_type:
        content = _clean(page.text)
        parser = ArticleParser()
        title = ""
        description = ""
        published_at = None
        links: list[dict[str, str]] = []
    else:
        parser = parse_article(page.text)
        content = parser.body_text()
        title = parser.title
        description = parser.description
        published_at = parser.published_at
        links = parser.result_links(page.url) if include_links else []

    if not content.strip():
        raise WebAccessError("网页正文为空或无法提取，可能依赖 JavaScript 动态渲染。")

    truncated = len(content) > max_chars or page.truncated
    return {
        "url": page.url,
        "title": title or parser.site_name,
        "description": description,
        "published_at": published_at,
        "site_name": parser.site_name,
        "content": content[:max_chars],
        "content_chars": len(content),
        "links": links,
        "truncated": truncated,
        "note": (
            "正文由启发式规则提取，已剔除脚本、导航、页眉页脚等非正文块；"
            "发布时间取自页面元数据，可能缺失或与正文日期不一致。"
        ),
    }


def build_tool() -> ToolDefinition:
    return ToolDefinition(
        name="web_page_reader",
        description=(
            "读取 http/https 网页并提取标题、发布时间、描述、正文与有用链接，"
            "自动清理脚本、导航、广告等无关内容。仅访问公网地址，禁止内网访问。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "要读取的网页链接"},
                "max_chars": {
                    "type": "integer",
                    "minimum": 500,
                    "maximum": 8000,
                    "default": 3000,
                    "description": "正文返回的最大字符数",
                },
                "include_links": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否提取页面中的有用链接",
                },
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        handler=web_page_reader,
        timeout_seconds=30.0,
        category="web",
        risk_level="medium",
        security_level="restricted",
        max_retries=1,
        tags=["web", "reader", "extraction"],
    )
