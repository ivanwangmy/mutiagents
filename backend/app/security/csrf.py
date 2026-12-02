from __future__ import annotations

from urllib.parse import urlparse

from fastapi import HTTPException, Request, status

from app.core.config import settings

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _origin(value: str) -> str | None:
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}"


def verify_request_origin(request: Request) -> None:
    """写操作同源校验（CSRF 基础保护）。

    浏览器会携带 Origin/Referer；同源或 CORS 白名单内才放行。
    无这两个头的非浏览器客户端（脚本、测试）不受影响，它们本来也无法利用 Cookie 发起 CSRF。
    """
    if request.method.upper() in SAFE_METHODS:
        return

    source = request.headers.get("origin") or request.headers.get("referer")
    if not source:
        return

    allowed = set(settings.cors_origin_list)
    host = request.headers.get("host")
    if host:
        allowed.add(f"{request.url.scheme}://{host}")

    origin = _origin(source)
    if origin is None or origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="请求来源不合法"
        )
