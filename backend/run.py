"""后端开发/验收启动入口。

Windows 原生运行时，uvicorn 在 win32 下硬编码使用 ProactorEventLoop
（见 uvicorn/loops/asyncio.py 中的 asyncio_loop_factory），而 psycopg 异步驱动
不兼容 ProactorEventLoop，会在 lifespan 连库时报：

    psycopg.InterfaceError: Psycopg cannot use the 'ProactorEventLoop' ...

uvicorn 通过 loop_factory 把循环类传给 asyncio.run，绕过 asyncio 的事件循环策略，
因此仅设置 WindowsSelectorEventLoopPolicy 无效。必须在调用 uvicorn.run 之前替换
该 factory，强制返回 SelectorEventLoop。Linux/macOS 下 factory 本就返回
SelectorEventLoop，此补丁无副作用。

用法：
    .venv\\Scripts\\python.exe run.py
"""
from __future__ import annotations

import asyncio
import sys

import uvicorn
import uvicorn.loops.asyncio as _uvicorn_asyncio_loops


def _selector_loop_factory(use_subprocess: bool = False):  # noqa: ARG001
    return asyncio.SelectorEventLoop


if sys.platform == "win32":
    # 覆盖 uvicorn 的 win32 Proactor 默认值，使 psycopg 异步连接可用
    _uvicorn_asyncio_loops.asyncio_loop_factory = _selector_loop_factory


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, loop="asyncio")
