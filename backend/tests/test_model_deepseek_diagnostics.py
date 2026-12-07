from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import openai
import pytest
import httpx2 as httpx

from app.model.base import ModelConfig, ModelError
from app.model.deepseek import DeepSeekProvider
from app.model.diagnostics import capture_model_calls


def _provider(*, base_url: str = "https://ark.example/v1") -> DeepSeekProvider:
    return DeepSeekProvider(
        ModelConfig(
            provider="ark",
            model="ep-test",
            base_url=base_url,
            api_key="sk-test-secret",
        )
    )


def _response(*, request_id: str = "req-ok") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content="回答", tool_calls=[]),
                finish_reason="stop",
            )
        ],
        usage=None,
        model="ep-test",
        _request_id=request_id,
    )


def _status_error(status: int, *, message: str = "upstream failure") -> openai.APIStatusError:
    response = httpx.Response(
        status,
        request=httpx.Request("POST", "https://ark.example/v1/chat/completions"),
        headers={"x-request-id": f"req-{status}"},
    )
    return openai.APIStatusError(message, response=response, body={"message": message})


@pytest.mark.asyncio
async def test_success_logs_attempt_count_latency_and_request_id(caplog) -> None:
    provider = _provider()
    provider.client.chat.completions.create = AsyncMock(return_value=_response())

    response = await provider.complete([{"role": "user", "content": "hello"}])

    assert response.content == "回答"
    assert provider.client.chat.completions.create.await_count == 1
    assert "outcome=success attempts=1 latency_ms=" in caplog.text
    assert "request_id=req-ok" in caplog.text


@pytest.mark.asyncio
async def test_retryable_server_error_recovers_with_bounded_retry(monkeypatch, caplog) -> None:
    provider = _provider()
    create = AsyncMock(side_effect=[_status_error(503), _response(request_id="req-recovered")])
    provider.client.chat.completions.create = create
    monkeypatch.setattr("app.model.deepseek.asyncio.sleep", AsyncMock())

    response = await provider.complete([{"role": "user", "content": "hello"}])

    assert response.content == "回答"
    assert create.await_count == 2
    assert "error_kind=server_error status_code=503 attempt=1 retry=True" in caplog.text
    assert "outcome=success attempts=2" in caplog.text


@pytest.mark.asyncio
async def test_non_retryable_request_error_fails_once_and_redacts_secrets(monkeypatch) -> None:
    provider = _provider(
        base_url="https://user:password@ark.example/v1?api_key=url-secret#frag"
    )
    error = _status_error(400, message="sk-test-secret url-secret")
    create = AsyncMock(side_effect=error)
    provider.client.chat.completions.create = create

    with pytest.raises(ModelError) as raised:
        await provider.complete([{"role": "user", "content": "private prompt"}])

    diagnostic = raised.value.to_diagnostic()
    assert raised.value.kind == "request_error"
    assert create.await_count == 1
    assert diagnostic["attempt_count"] == 1
    assert diagnostic["attempts"][0]["status_code"] == 400
    assert diagnostic["request_id"] == "req-400"
    serialized = repr(diagnostic)
    assert "password" not in serialized
    assert "url-secret" not in serialized
    assert "sk-test-secret" not in serialized
    assert "private prompt" not in serialized
    assert diagnostic["endpoint"] == "https://ark.example/v1"


@pytest.mark.asyncio
async def test_timeout_is_not_retried_because_request_may_have_been_processed() -> None:
    provider = _provider()
    timeout = openai.APITimeoutError(
        request=httpx.Request("POST", "https://ark.example/v1/chat/completions")
    )
    create = AsyncMock(side_effect=timeout)
    provider.client.chat.completions.create = create

    with pytest.raises(ModelError) as raised:
        await provider.complete([{"role": "user", "content": "hello"}])

    assert raised.value.kind == "timeout"
    assert create.await_count == 1
    assert raised.value.to_diagnostic()["attempt_count"] == 1


@pytest.mark.asyncio
async def test_retry_exhaustion_retains_both_attempts(monkeypatch) -> None:
    provider = _provider()
    create = AsyncMock(side_effect=[_status_error(503), _status_error(503)])
    provider.client.chat.completions.create = create
    monkeypatch.setattr("app.model.deepseek.asyncio.sleep", AsyncMock())

    with pytest.raises(ModelError) as raised:
        await provider.complete([{"role": "user", "content": "hello"}])

    diagnostic = raised.value.to_diagnostic()
    assert raised.value.kind == "server_error"
    assert create.await_count == 2
    assert diagnostic["attempt_count"] == 2
    assert [entry["status_code"] for entry in diagnostic["attempts"]] == [503, 503]
    assert [entry["attempt"] for entry in diagnostic["attempts"]] == [1, 2]


@pytest.mark.asyncio
@pytest.mark.parametrize("status,kind", [(401, "auth_error"), (403, "auth_error"),
    (404, "endpoint_error"), (422, "request_error"), (501, "server_error")])
async def test_non_retryable_status_fails_directly(status, kind) -> None:
    provider = _provider()
    assert provider.client.max_retries == 0
    create = AsyncMock(side_effect=_status_error(status))
    provider.client.chat.completions.create = create
    with capture_model_calls() as records, pytest.raises(ModelError) as raised:
        await provider.complete([])
    assert raised.value.kind == kind
    assert create.await_count == len(records) == 1
    assert records[0]["retry"] is False


@pytest.mark.asyncio
async def test_rate_limit_recovery_records_each_attempt_and_backoff(monkeypatch) -> None:
    provider = _provider()
    provider.client.chat.completions.create = AsyncMock(side_effect=[_status_error(429), _response()])
    sleep = AsyncMock()
    monkeypatch.setattr("app.model.deepseek.asyncio.sleep", sleep)
    with capture_model_calls() as records:
        await provider.complete([])
    assert [r["outcome"] for r in records] == ["failed", "success"]
    assert [r["attempt"] for r in records] == [1, 2]
    assert len({r["call_id"] for r in records}) == 1
    assert records[0]["error_kind"] == "rate_limit"
    assert all(r["latency_ms"] >= 0 for r in records)
    sleep.assert_awaited_once_with(0.2)


@pytest.mark.asyncio
async def test_connection_error_does_not_duplicate_uncertain_request() -> None:
    provider = _provider()
    provider.client.chat.completions.create = AsyncMock(side_effect=openai.APIConnectionError(
        request=httpx.Request("POST", "https://ark.example/v1")))
    with pytest.raises(ModelError) as raised:
        await provider.complete([])
    assert raised.value.kind == "connection_error"
    assert provider.client.chat.completions.create.await_count == 1


@pytest.mark.asyncio
async def test_malformed_response_is_parse_failure_not_success() -> None:
    provider = _provider()
    provider.client.chat.completions.create = AsyncMock(return_value=SimpleNamespace(choices=[]))
    with capture_model_calls() as records, pytest.raises(ModelError) as raised:
        await provider.complete([])
    assert raised.value.kind == "response_error"
    assert records[0]["phase"] == "response_parse"
    assert records[0]["outcome"] == "failed"
    assert provider.client.chat.completions.create.await_count == 1


@pytest.mark.asyncio
async def test_stream_partial_output_failure_is_recorded_without_replay() -> None:
    provider = _provider()
    async def chunks():
        yield SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason=None,
            delta=SimpleNamespace(content="partial", tool_calls=[]))])
        raise _status_error(503, message="sk-test-secret private student")
    provider.client.chat.completions.create = AsyncMock(return_value=chunks())
    with capture_model_calls() as records:
        result = [chunk async for chunk in provider.stream([])]
    assert [chunk.type for chunk in result] == ["text", "error"]
    assert result[-1].meta["phase"] == "stream_read"
    assert result[-1].meta["attempt_count"] == 1
    assert "sk-test-secret" not in repr(result[-1].meta)
    assert "private student" not in repr(records)
    assert provider.client.chat.completions.create.await_count == 1


@pytest.mark.asyncio
async def test_sensitive_request_id_and_error_text_never_enter_logs(caplog) -> None:
    provider = _provider()
    error = _status_error(401, message="Authorization: Bearer sk-test-secret student@example.com")
    error.response.headers["x-request-id"] = "sk-test-secret"
    error.request_id = "sk-test-secret"
    provider.client.chat.completions.create = AsyncMock(side_effect=error)
    with capture_model_calls() as records, pytest.raises(ModelError) as raised:
        await provider.complete([{"role": "user", "content": "private student prompt"}])
    visible = repr(records) + caplog.text + repr(raised.value.to_diagnostic()) + str(raised.value)
    for sensitive in ("sk-test-secret", "student@example.com", "private student prompt", "Authorization"):
        assert sensitive not in visible
    assert records[0]["request_id"] is None


@pytest.mark.asyncio
async def test_cancellation_records_attempt_and_propagates() -> None:
    import asyncio
    provider = _provider()
    provider.client.chat.completions.create = AsyncMock(side_effect=asyncio.CancelledError())
    with capture_model_calls() as records, pytest.raises(asyncio.CancelledError):
        await provider.complete([])
    assert records[0]["outcome"] == "cancelled"
    assert provider.client.chat.completions.create.await_count == 1


@pytest.mark.asyncio
async def test_concurrent_collectors_are_isolated_and_reset() -> None:
    import asyncio
    from app.model.diagnostics import record_model_attempt
    async def worker(label):
        with capture_model_calls() as records:
            record_model_attempt({"label": label})
            await asyncio.sleep(0)
            return records
    with capture_model_calls() as outer:
        a, b = await asyncio.gather(worker("a"), worker("b"))
        record_model_attempt({"label": "outer"})
    assert a == [{"label": "a"}]
    assert b == [{"label": "b"}]
    assert outer == [{"label": "outer"}]
