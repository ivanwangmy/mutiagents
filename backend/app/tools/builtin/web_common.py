from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 512 * 1024

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "metadata.google.internal",
}
_CHARSET_IN_META = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?\s*([a-zA-Z0-9_\-]+)""", re.IGNORECASE
)
# 显式列出必须阻断的内网/保留网段，避免 is_private 把 198.18.0.0/15
# （本地代理常用的 fake-IP 网段）也误判为内网而阻断正常公网访问。
_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(item)
    for item in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


class WebAccessError(Exception):
    """网页访问失败：网络错误、非法状态码、内容过长或安全策略拦截。"""


@dataclass(slots=True)
class FetchedPage:
    url: str
    status_code: int
    content_type: str
    text: str
    truncated: bool = False


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not any(ip in network for network in _BLOCKED_NETWORKS)


async def ensure_public_url(url: str) -> str:
    """校验链接只指向公网 http/https 资源，阻断 SSRF 与内网探测。"""
    raw = (url or "").strip()
    if not raw:
        raise WebAccessError("链接不能为空")
    parsed = urlsplit(raw)
    if parsed.scheme not in {"http", "https"}:
        raise WebAccessError("仅允许 http/https 链接")
    if not parsed.hostname:
        raise WebAccessError("链接缺少域名")
    if parsed.username or parsed.password:
        raise WebAccessError("链接不允许包含用户名或密码")
    host = parsed.hostname.lower().rstrip(".")
    if (
        host in _BLOCKED_HOSTS
        or host.endswith(".localhost")
        or host.endswith(".internal")
        or host.endswith(".local")
    ):
        raise WebAccessError(f"出于安全限制，禁止访问内网地址：{host}")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise WebAccessError(f"域名解析失败：{host}") from exc
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except ValueError:
            raise WebAccessError(f"域名解析结果异常：{host}") from None
        if not _is_public_ip(ip):
            raise WebAccessError(f"出于安全限制，禁止访问内网地址：{host} -> {ip}")
    return raw


def _decode(raw: bytes, content_type: str) -> str:
    charset = None
    match = re.search(r"charset=([a-zA-Z0-9_\-]+)", content_type or "")
    if match:
        charset = match.group(1)
    if not charset:
        meta = _CHARSET_IN_META.search(raw[:4096])
        if meta:
            charset = meta.group(1).decode("ascii", "ignore")
    for candidate in (charset, "utf-8"):
        if not candidate:
            continue
        try:
            return raw.decode(candidate, errors="replace")
        except LookupError:
            continue
    return raw.decode("utf-8", errors="replace")


async def fetch(
    url: str,
    *,
    method: str = "GET",
    data: dict[str, Any] | None = None,
    timeout: float = 15.0,
    max_bytes: int = DEFAULT_MAX_BYTES,
    headers: dict[str, str] | None = None,
) -> FetchedPage:
    """抓取公网资源，手动校验每一跳重定向并限制响应体大小。"""
    current = await ensure_public_url(url)
    request_headers = {**DEFAULT_HEADERS, **(headers or {})}
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, headers=request_headers
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                async with client.stream(method, current, data=data) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise WebAccessError("服务器返回重定向但缺少 Location")
                        current = await ensure_public_url(urljoin(current, location))
                        continue
                    if response.status_code >= 400:
                        raise WebAccessError(
                            f"请求失败：HTTP {response.status_code}（{current}）"
                        )
                    chunks: list[bytes] = []
                    total = 0
                    truncated = False
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            chunks.append(chunk[: max_bytes - (total - len(chunk))])
                            truncated = True
                            break
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    content_type = response.headers.get("content-type", "")
                    return FetchedPage(
                        url=str(response.url),
                        status_code=response.status_code,
                        content_type=content_type,
                        text=_decode(body, content_type),
                        truncated=truncated,
                    )
            except httpx.TimeoutException as exc:
                raise WebAccessError(f"请求超时（{timeout} 秒）：{current}") from exc
            except httpx.HTTPError as exc:
                raise WebAccessError(f"网络请求失败：{type(exc).__name__}: {exc}") from exc
        raise WebAccessError(f"重定向次数超过 {MAX_REDIRECTS} 次，已终止")


def domain_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host
