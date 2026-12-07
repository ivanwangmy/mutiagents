"""Request-scoped operational metadata; never store prompts or response bodies."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_records: ContextVar[list[dict[str, Any]] | None] = ContextVar("model_call_records", default=None)


@contextmanager
def capture_model_calls() -> Iterator[list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    token = _records.set(records)
    try:
        yield records
    finally:
        _records.reset(token)


def record_model_attempt(record: dict[str, Any]) -> None:
    records = _records.get()
    if records is not None:
        records.append(dict(record))
