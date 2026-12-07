from __future__ import annotations

import json
import asyncio
import time
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import openai
from openai import AsyncOpenAI

from app.core.logging import get_logger
from app.model.base import (
    ModelConfig,
    ModelError,
    ModelResponse,
    ModelStreamChunk,
    ModelUsage,
    ToolCallRequest,
)
from app.model.diagnostics import record_model_attempt
from app.core.knowledge_trace import observe_model_input

logger = get_logger(__name__)

MAX_CALL_ATTEMPTS = 2
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
RETRY_BACKOFF_SECONDS = 0.2


class DeepSeekProvider:
    """DeepSeek OpenAI 兼容适配器。

    关键约束：
    - 密钥只来自后端配置；
    - 默认关闭 thinking，避免 reasoning tokens 挤占正文并抬高成本；
    - usage 全部回传，供任务预算统计。
    """

    name = "deepseek"
    # DeepSeek 通过 OpenAI 兼容接口提供原生 function calling
    supports_native_tools = True

    def __init__(self, config: ModelConfig) -> None:
        if not config.api_key:
            raise ModelError("缺少模型 API Key", kind="config_error")
        self.config = config
        self.client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout_seconds,
            # SDK-level retries hide attempt counts. Retries below are explicit
            # and bounded so they can be diagnosed and tested.
            max_retries=0,
        )

    def _extra_body(self) -> dict[str, Any] | None:
        if self.config.thinking_enabled:
            return None
        return {"thinking": {"type": "disabled"}}

    def _payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | None,
        response_format: dict[str, Any] | None,
        max_tokens: int | None,
        temperature: float | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": max_tokens or self.config.max_tokens,
            "temperature": self.config.temperature if temperature is None else temperature,
            "stream": stream,
        }
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format
        extra = self._extra_body()
        if extra:
            payload["extra_body"] = extra
        if stream:
            payload["stream_options"] = {"include_usage": True}
        return payload

    @staticmethod
    def _usage(raw_usage: Any) -> ModelUsage:
        if raw_usage is None:
            return ModelUsage()
        details = getattr(raw_usage, "completion_tokens_details", None)
        reasoning = getattr(details, "reasoning_tokens", 0) or 0 if details else 0
        return ModelUsage(
            prompt_tokens=raw_usage.prompt_tokens or 0,
            completion_tokens=raw_usage.completion_tokens or 0,
            reasoning_tokens=reasoning,
        )

    def _safe_request_id(self, request_id: Any) -> str | None:
        value = str(request_id or "")
        if not value or self.config.api_key in value or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", value):
            return None
        return value

    def _request_id(self, exc: Exception) -> str | None:
        request_id = getattr(exc, "request_id", None)
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        if not request_id and headers:
            request_id = headers.get("x-request-id")
        return self._safe_request_id(request_id)

    def _safe_endpoint(self) -> str:
        parsed = urlsplit(self.config.base_url)
        # Strip credentials, query and fragment in case a custom endpoint URL
        # accidentally contains sensitive parameters.
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))

    def _wrap_error(self, exc: Exception, *, phase: str = "complete") -> ModelError:
        status_code = getattr(exc, "status_code", None)
        if status_code is None:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
        error_type = type(exc).__name__
        if isinstance(exc, (openai.APITimeoutError, TimeoutError)):
            kind, message = "timeout", "模型调用超时"
        elif isinstance(exc, openai.AuthenticationError) or status_code in {401, 403}:
            kind, message = "auth_error", "模型鉴权失败，请检查服务配置"
        elif isinstance(exc, openai.RateLimitError) or status_code == 429:
            kind, message = "rate_limit", "模型服务限流"
        elif isinstance(exc, openai.APIConnectionError):
            kind, message = "connection_error", "模型服务连接失败"
        elif status_code == 404:
            kind, message = "endpoint_error", "模型端点不存在或不可用"
        elif isinstance(status_code, int) and 400 <= status_code < 500:
            kind, message = "request_error", "模型服务拒绝了请求，请检查请求参数"
        elif isinstance(status_code, int) and status_code >= 500:
            kind, message = "server_error", "模型服务暂时不可用"
        elif isinstance(exc, openai.APIError):
            kind, message = "unclassified_api_error", "模型服务返回未分类 API 错误"
        elif phase == "response_parse":
            kind, message = "response_error", "模型响应结构无法解析"
        else:
            kind, message = "unknown", "模型调用失败"
        diagnostics = {
            "provider": self.config.provider,
            "model": self.config.model,
            "endpoint": self._safe_endpoint(),
            "phase": phase,
            "timeout_seconds": self.config.timeout_seconds,
            "error_type": error_type,
            "status_code": status_code,
            "request_id": self._request_id(exc),
        }
        return ModelError(message, kind=kind, diagnostics=diagnostics)

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        # Read timeouts are deliberately not retried: the provider may already
        # have completed and billed the request even though the response was lost.
        if isinstance(exc, (openai.APITimeoutError, TimeoutError)):
            return False
        # Connection failures can also occur after upload. Without a reliable
        # pre-send signal, avoid automatically issuing a second paid request.
        if isinstance(exc, openai.APIConnectionError):
            return False
        status_code = getattr(exc, "status_code", None)
        return status_code in RETRYABLE_STATUS_CODES

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = "auto",
        response_format: dict[str, Any] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        payload = self._payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            response_format=response_format,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=False,
        )
        attempts: list[dict[str, Any]] = []
        call_id = str(uuid.uuid4())
        observe_model_input(messages, call_id=call_id)
        common = {
            "call_id": call_id, "provider": self.config.provider,
            "model": self.config.model, "endpoint": self._safe_endpoint(), "phase": "complete",
            "timeout_seconds": self.config.timeout_seconds,
        }
        completion = None
        for attempt in range(1, MAX_CALL_ATTEMPTS + 1):
            started = time.perf_counter()
            phase = "complete"
            try:
                completion = await self.client.chat.completions.create(**payload)
                phase = "response_parse"
                response = self._parse_response(completion)
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                info = {"attempt": attempt, "outcome": "success", "latency_ms": elapsed_ms,
                        "status_code": 200, "request_id": self._safe_request_id(getattr(completion, "_request_id", None))}
                attempts.append(info)
                record_model_attempt({**common, **info, "retry": False})
                logger.info(
                    "model_call provider=%s model=%s phase=complete outcome=success attempts=%d latency_ms=%d request_id=%s",
                    self.config.provider,
                    self.config.model,
                    attempt,
                    elapsed_ms,
                    info["request_id"],
                )
                return response
            except asyncio.CancelledError:
                record_model_attempt({**common, "attempt": attempt, "outcome": "cancelled",
                                      "error_kind": "cancelled", "retry": False,
                                      "latency_ms": int((time.perf_counter() - started) * 1000)})
                raise
            except Exception as exc:  # noqa: BLE001
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                wrapped = self._wrap_error(exc, phase=phase)
                attempt_info = {
                    "attempt": attempt,
                    "phase": phase,
                    "outcome": "failed",
                    "error_kind": wrapped.kind,
                    "error_type": wrapped.diagnostics.get("error_type"),
                    "status_code": wrapped.diagnostics.get("status_code"),
                    "request_id": wrapped.diagnostics.get("request_id"),
                    "latency_ms": elapsed_ms,
                }
                attempts.append(attempt_info)
                retry = phase == "complete" and self._is_retryable(exc) and attempt < MAX_CALL_ATTEMPTS
                record_model_attempt({**common, "phase": phase, **attempt_info, "retry": retry})
                logger.warning(
                    "model_call provider=%s model=%s phase=%s outcome=failed error_kind=%s status_code=%s attempt=%d retry=%s latency_ms=%d request_id=%s",
                    self.config.provider,
                    self.config.model,
                    phase,
                    wrapped.kind,
                    wrapped.diagnostics.get("status_code"),
                    attempt,
                    retry,
                    elapsed_ms,
                    wrapped.diagnostics.get("request_id"),
                )
                if retry:
                    await asyncio.sleep(RETRY_BACKOFF_SECONDS * attempt)
                    continue
                wrapped.diagnostics.update(
                    {"call_id": call_id, "attempt_count": attempt, "attempts": attempts, "outcome": "failed"}
                )
                raise wrapped from None

        if completion is None:  # Defensive guard; the loop always returns or raises.
            raise ModelError("模型调用失败", kind="unknown")

    def _parse_response(self, completion: Any) -> ModelResponse:
        choice = completion.choices[0]
        message = choice.message
        tool_calls: list[ToolCallRequest] = []
        for call in message.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {"__raw__": call.function.arguments}
            tool_calls.append(
                ToolCallRequest(id=call.id, name=call.function.name, arguments=arguments)
            )

        return ModelResponse(
            content=message.content or "",
            finish_reason=choice.finish_reason or "stop",
            tool_calls=tool_calls,
            usage=self._usage(completion.usage),
            model=completion.model,
            reasoning_content=getattr(message, "reasoning_content", "") or "",
        )

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = "auto",
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> AsyncIterator[ModelStreamChunk]:
        payload = self._payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            response_format=None,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=True,
        )
        usage: ModelUsage | None = None
        finish_reason: str | None = None
        pending: dict[int, dict[str, str]] = {}
        started = time.perf_counter()
        call_id = str(uuid.uuid4())
        observe_model_input(messages, call_id=call_id)
        phase = "stream_connect"
        common = {"call_id": call_id, "provider": self.config.provider,
                  "model": self.config.model, "endpoint": self._safe_endpoint(),
                  "timeout_seconds": self.config.timeout_seconds}
        stream = None
        try:
            stream = await self.client.chat.completions.create(**payload)
            phase = "stream_read"
            async for chunk in stream:
                if chunk.usage:
                    usage = self._usage(chunk.usage)
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
                delta = choice.delta
                if delta is None:
                    continue
                for call in delta.tool_calls or []:
                    index = call.index or 0
                    entry = pending.setdefault(
                        index, {"id": "", "name": "", "arguments": ""}
                    )
                    if call.id:
                        entry["id"] = call.id
                    if call.function is not None:
                        if call.function.name:
                            entry["name"] += call.function.name
                        if call.function.arguments:
                            entry["arguments"] += call.function.arguments
                if delta.content:
                    yield ModelStreamChunk(type="text", text=delta.content)

            tool_calls: list[ToolCallRequest] = []
            for index in sorted(pending):
                entry = pending[index]
                if not entry["name"]:
                    continue
                try:
                    arguments = json.loads(entry["arguments"] or "{}")
                except json.JSONDecodeError:
                    arguments = {"__raw__": entry["arguments"]}
                tool_calls.append(
                    ToolCallRequest(
                        id=entry["id"] or f"call_{index}",
                        name=entry["name"],
                        arguments=arguments,
                    )
                )
            if tool_calls:
                yield ModelStreamChunk(type="tool_calls", tool_calls=tool_calls)
            record_model_attempt({**common, "phase": phase, "attempt": 1,
                                  "outcome": "success", "status_code": 200,
                                  "request_id": self._safe_request_id(
                                      getattr(getattr(stream, "response", None), "headers", {}).get("x-request-id")),
                                  "latency_ms": int((time.perf_counter() - started) * 1000), "retry": False})
            yield ModelStreamChunk(type="done", finish_reason=finish_reason, usage=usage)
        except asyncio.CancelledError:
            record_model_attempt({**common, "phase": phase, "attempt": 1,
                                  "outcome": "cancelled", "error_kind": "cancelled",
                                  "latency_ms": int((time.perf_counter() - started) * 1000), "retry": False})
            raise
        except Exception as exc:  # noqa: BLE001
            wrapped = self._wrap_error(exc, phase=phase)
            if not wrapped.diagnostics.get("request_id"):
                wrapped.diagnostics["request_id"] = self._safe_request_id(
                    getattr(getattr(stream, "response", None), "headers", {}).get("x-request-id"))
            wrapped.diagnostics.update(
                {
                    "call_id": call_id,
                    "attempt_count": 1,
                    "attempts": [
                        {
                            "attempt": 1,
                            "outcome": "failed",
                            "error_kind": wrapped.kind,
                            "error_type": wrapped.diagnostics.get("error_type"),
                            "status_code": wrapped.diagnostics.get("status_code"),
                            "request_id": wrapped.diagnostics.get("request_id"),
                            "latency_ms": int((time.perf_counter() - started) * 1000),
                        }
                    ],
                    "outcome": "failed",
                }
            )
            record_model_attempt({**common, "phase": phase,
                                  **wrapped.diagnostics["attempts"][0], "retry": False})
            logger.warning(
                "model_call provider=%s model=%s phase=stream outcome=failed error_kind=%s status_code=%s request_id=%s",
                self.config.provider,
                self.config.model,
                wrapped.kind,
                wrapped.diagnostics.get("status_code"),
                wrapped.diagnostics.get("request_id"),
            )
            yield ModelStreamChunk(
                type="error", error=wrapped.kind, meta=wrapped.to_diagnostic()
            )
        finally:
            if stream is not None and hasattr(stream, "close"):
                try:
                    await stream.close()
                except Exception as exc:
                    logger.warning("model_stream_close_failed error_type=%s", type(exc).__name__)
