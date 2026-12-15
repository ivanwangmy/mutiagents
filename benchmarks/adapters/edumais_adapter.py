from __future__ import annotations

import asyncio
import atexit
import hashlib
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

BENCHMARKS_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BENCHMARKS_DIR.parent
BACKEND_DIR = PROJECT_DIR / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.executor import build_chat_messages  # noqa: E402
from app.agents.registry import registry  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.model.registry import model_registry  # noqa: E402
from app.models import Message  # noqa: E402
from app.utils.tokens import estimate_tokens  # noqa: E402

from .base_adapter import BaseAdapter, truncate_at_stop  # noqa: E402

ADAPTER_VERSION = "edumais-direct-v2"
AGENT_IDS = {"alex": "alex", "mia": "mia", "ethan": "ethan"}

if not registry.is_loaded():
    registry.load()

# AsyncOpenAI 客户端会被 ModelRegistry 缓存复用；共享一个 Runner 避免
# asyncio.run 每次新建/关闭循环导致的 RuntimeError，并在退出时统一清理。
_RUNNER = asyncio.Runner()
atexit.register(_RUNNER.close)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    if not path.exists():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(PROJECT_DIR), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


class EduMAISAdapter(BaseAdapter):
    """直连 EduMAIS 真实 Agent 的只读评测适配器。

    使用 AgentRegistry 组装的真实 System Prompt 和 ModelRegistry 配置的真实模型；
    不创建 Conversation/Message 记录，不写业务库，不执行课堂工具循环。
    """

    def __init__(self, max_output_tokens: int | None = None) -> None:
        self.max_output_tokens = max_output_tokens or settings.max_output_tokens
        self.git_commit = _git_commit()

    def agent_version(self, agent_name: str) -> dict[str, Any]:
        agent_id = AGENT_IDS[agent_name.lower()]
        profile = registry.get(agent_id)
        persona_path = BACKEND_DIR / "app" / "agents" / "personas" / f"{agent_id}.yaml"
        prompt_path = BACKEND_DIR / "app" / "agents" / "prompts" / f"{agent_id}.md"
        return {
            "agent_id": profile.id,
            "agent_name": profile.name,
            "role": profile.role,
            "role_label": profile.role_label,
            "system_prompt_path": profile.system_prompt_path,
            "system_prompt_sha256": _sha256_text(profile.system_prompt),
            "persona_file_sha256": _sha256_file(persona_path),
            "prompt_file_sha256": _sha256_file(prompt_path),
            "runtime_model": profile.runtime.model,
            "runtime_temperature": profile.runtime.temperature,
            "runtime_max_output_tokens": profile.runtime.max_output_tokens,
            "git_commit": self.git_commit,
        }

    def run_agent(
        self,
        agent_name: str,
        user_message: str,
        conversation_history: list[dict[str, Any]] | None = None,
        context: str | None = None,
        *,
        stop: str | Iterable[str] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        return _RUNNER.run(
            self.run_agent_async(
                agent_name,
                user_message,
                conversation_history,
                context,
                stop=stop,
                max_tokens=max_tokens,
            )
        )

    async def run_agent_async(
        self,
        agent_name: str,
        user_message: str,
        conversation_history: list[dict[str, Any]] | None = None,
        context: str | None = None,
        *,
        stop: str | Iterable[str] | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        agent_id = AGENT_IDS.get(str(agent_name).lower())
        result: dict[str, Any] = {
            "agent_name": agent_name,
            "adapter": ADAPTER_VERSION,
            "response": "",
            "latency_ms": 0.0,
            "token_usage": {},
            "model": "",
            "status": "error",
            "error": "",
        }
        if agent_id is None:
            result["error"] = f"未知 Agent：{agent_name}"
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
            return result

        try:
            profile = registry.get(agent_id)
            history: list[Message] = []
            for item in conversation_history or []:
                history.append(
                    Message(
                        content=str(item.get("content", "")),
                        sender_type=str(item.get("sender_type", "user")),
                        sender_agent_id=item.get("sender_agent_id"),
                    )
                )

            question = user_message
            if context:
                question = f"{question}\n\n[评测上下文]\n{context}"

            messages = build_chat_messages(profile, question, history)
            output_limit = min(
                max_tokens or self.max_output_tokens,
                profile.runtime.max_output_tokens,
                settings.max_output_tokens,
            )
            provider = model_registry.get(
                model=profile.runtime.model,
                temperature=profile.runtime.temperature,
                max_tokens=output_limit,
            )
            response = await provider.complete(
                messages=messages,
                max_tokens=output_limit,
                temperature=profile.runtime.temperature,
            )
            content = truncate_at_stop(response.content or "", stop)
            usage = response.usage
            result.update(
                status="success",
                response=content,
                model=response.model or settings.model_name,
                model_provider=settings.model_provider,
                model_base_url=settings.model_base_url,
                configured_model=settings.model_name,
                thinking_enabled=settings.deepseek_thinking_enabled,
                token_usage={
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "reasoning_tokens": usage.reasoning_tokens,
                    "total_tokens": usage.total_tokens,
                },
                prompt_tokens_estimate=sum(
                    estimate_tokens(str(item.get("content", ""))) for item in messages
                ),
                finish_reason=response.finish_reason,
                tool_loop_enabled=False,
                memory_retrieval_enabled=False,
                production_db_write=False,
                version=self.agent_version(agent_name),
                message_count=len(messages),
            )
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
            diagnostics = getattr(exc, "diagnostics", None)
            if diagnostics is None and hasattr(exc, "to_diagnostic"):
                diagnostics = exc.to_diagnostic()
            if diagnostics:
                result["error_diagnostics"] = diagnostics
        finally:
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return result
