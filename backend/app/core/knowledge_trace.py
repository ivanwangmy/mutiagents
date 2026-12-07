"""Read-only retrieval provenance. Raw tool items live only in request memory.

Persisted records contain allowlisted identifiers/counts, never queries, snippets,
document titles, caller identities, prompts, or exception text.
"""
from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator

KNOWLEDGE_TOOLS = frozenset({
    "major_knowledge_search", "knowledge_retrieval", "knowledge_graph_query",
    "course_relation_query", "course_profile_query", "learning_resource_query", "exercise_generate",
})
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,160}\Z")
_STATUSES = {"hit", "no_match", "access_denied", "scope_unavailable", "invalid_request"}


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def safe_id(value: Any) -> str | None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        return None
    from app.core.config import settings
    if value.lower().startswith(("sk-", "ark-", "bearer")) or (settings.model_api_key and settings.model_api_key in value):
        return None
    return value


def _number(value: Any) -> int | float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _choice(value: Any, allowed: set[str]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _items(value: Any, depth: int = 0):
    if depth > 9:
        return
    if isinstance(value, list):
        for item in value[:200]:
            yield from _items(item, depth + 1)
    elif isinstance(value, dict):
        source = value.get("source")
        is_local = isinstance(source, str) and "chunk_index" in value
        if (value.get("chunk_id") or value.get("source_id") or is_local
                or isinstance(source, dict) and (source.get("id") or source.get("title"))
                or value.get("id") and (value.get("relation_type") or value.get("direction") and value.get("curriculum_course_id"))):
            yield value
        for key, item in value.items():
            if key not in {"caller", "candidates", "source", "evidence", "guidance"}:
                yield from _items(item, depth + 1)


def evidence_metadata(item: dict[str, Any]) -> dict[str, Any] | None:
    source = item.get("source") if isinstance(item.get("source"), dict) else {}
    point = item.get("knowledge_point") if isinstance(item.get("knowledge_point"), dict) else {}
    chapter = item.get("chapter") if isinstance(item.get("chapter"), dict) else {}
    course = item.get("course") if isinstance(item.get("course"), dict) else {}
    location = item.get("location") or {}
    source_id = safe_id(source.get("id") or item.get("source_id"))
    chunk_id = safe_id(item.get("chunk_id"))
    point_id = safe_id(item.get("knowledge_point_id") or point.get("id") or (item.get("id") if item.get("source_id") else None))
    relation_id = safe_id(item.get("id")) if item.get("relation_type") or item.get("direction") else None
    local = item.get("source") if isinstance(item.get("source"), str) and "chunk_index" in item else None
    if chunk_id:
        evidence_id = "chunk:" + chunk_id
    elif relation_id:
        evidence_id = "relation:" + relation_id
    elif point_id:
        evidence_id = "point:" + point_id
    elif source_id:
        evidence_id = "source:" + source_id
    elif local:
        evidence_id = "local:" + fingerprint(local + ":" + str(item.get("chunk_index")))
    else:
        return None
    title = source.get("title") or item.get("source_title") or item.get("title") or local
    result = {
        "evidence_id": evidence_id, "source_id": source_id, "chunk_id": chunk_id,
        "point_id": point_id, "relation_id": relation_id,
        "chapter_id": safe_id(item.get("chapter_id") or chapter.get("id") or location.get("chapter_id")),
        "course_id": safe_id(item.get("course_id") or course.get("id")),
        "curriculum_course_id": safe_id(item.get("curriculum_course_id")),
        "source_version": safe_id(source.get("source_version") or item.get("source_version")),
        "review_status": _choice(source.get("review_status") or item.get("review_status"), {"approved", "pending", "rejected"}),
        "relation_status": _choice(item.get("status"), {"approved", "pending", "rejected"}),
        "page": _number(item.get("page", location.get("page", item.get("source_page")))),
        "page_from": _number(chapter.get("page_from")), "page_to": _number(chapter.get("page_to")),
        "chunk_index": _number(item.get("chunk_index", location.get("chunk_index"))),
        "title_sha256": fingerprint(title) if isinstance(title, str) and title else None,
        "source_locator_sha256": fingerprint(local) if local else None,
    }
    result["missing_attributes"] = [key for key in ("source_id", "source_version", "review_status", "page") if result[key] is None]
    return result


@dataclass
class KnowledgeCapture:
    calls: list[dict[str, Any]] = field(default_factory=list)
    # Private matching material: never serialized or included in events.
    _items: list[tuple[dict[str, Any], dict[str, Any], str, list[str]]] = field(default_factory=list, repr=False)


_capture: ContextVar[KnowledgeCapture | None] = ContextVar("knowledge_capture", default=None)


@contextmanager
def capture_knowledge_calls() -> Iterator[KnowledgeCapture]:
    capture = KnowledgeCapture()
    token = _capture.set(capture)
    try:
        yield capture
    finally:
        _capture.reset(token)
        capture._items.clear()


def record_retrieval(*, name: str, arguments: dict[str, Any], result: Any,
                     task_id: str | None, call_id: str, agent_id: str) -> dict[str, Any] | None:
    if name not in KNOWLEDGE_TOOLS:
        return None
    data = result.result if isinstance(result.result, dict) else {}
    reason = data.get("reason")
    if not result.ok:
        status = "access_denied" if result.error_type == "permission" else "tool_failed"
    elif _choice(data.get("retrieval_status"), _STATUSES):
        status = data["retrieval_status"]
    elif data.get("scoped") is False or reason in {"unauthenticated", "course_forbidden", "point_forbidden", "forbidden_role"}:
        status = "access_denied"
    elif reason in {"course_required", "course_not_found"}:
        status = "scope_unavailable"
    elif reason in {"query_required", "point_course_mismatch"}:
        status = "invalid_request"
    elif reason == "no_grounding":
        status = "not_grounded"
    else:
        status = "no_match" if data.get("unknown") or data.get("no_results") else "unknown"
    scope = data.get("scope") or {}
    course = data.get("course") if isinstance(data.get("course"), dict) else {}
    coverage = data.get("coverage") or {}
    retrieval = data.get("retrieval") or {}
    trace = {
        "schema_version": "r3.1", "task_id": safe_id(task_id), "tool_call_id": safe_id(call_id),
        "tool": name, "agent_id": safe_id(agent_id), "stage": "tool_return", "status": status,
        "duration_ms": result.duration_ms,
        "reason": _choice(reason, {"unauthenticated", "course_forbidden", "point_forbidden", "forbidden_role",
                                   "course_required", "course_not_found", "query_required", "point_course_mismatch",
                                   "no_grounding", "permission", "validation"}),
        "error_type": result.error_type if result.error_type in {"permission", "limit", "validation", "timeout", "execution"} else None,
        "scope": {"data_source": "local_documents" if name == "knowledge_retrieval" else "authorized_database",
                  "requested_course_id": safe_id(arguments.get("course_id")),
                  "effective_course_id": safe_id(course.get("id") or scope.get("effective_course_filter")),
                  "school_id": safe_id(scope.get("school_id")),
                  "scoped": data.get("scoped") if isinstance(data.get("scoped"), bool) else None},
        "filters": diagnostic_arguments(arguments)["filters"],
        "limits": {key: _number(arguments.get(key)) for key in ("top_k", "min_score", "limit")},
        "query_recorded": False,
        "coverage": {key: _number(coverage.get(key)) for key in ("eligible_sources_with_chunks", "eligible_chunks")},
        "candidate_count": _number(retrieval.get("candidate_count")),
        "retrieval_backend": {key: _choice(retrieval.get(key), {
            "postgresql_full_text+ilike+python_bm25", "ilike+python_bm25_fallback", "tfidf_char_ngram"})
            for key in ("keyword_backend", "semantic_backend")},
        "effective_mode": _choice(data.get("mode"), {"keyword", "semantic", "hybrid"}),
        "corpus_files": _number(retrieval.get("corpus_files")),
        "corpus_chunks": _number(retrieval.get("corpus_chunks")),
        "retrieval_truncated": next((retrieval[key] for key in ("candidates_truncated", "truncated")
                                     if isinstance(retrieval.get(key), bool)), None),
        "applied_constraints": (["configured_local_root", "supported_text_files", "score_threshold"]
                                if name == "knowledge_retrieval" else
                                ["caller_scope", "source_review_approved", "published_curriculum_when_applicable"]),
        "reported_count": _number(data.get("count")),
        "evidence": [], "model_inputs": [],
        "conflict_status": "reported_conflict" if data.get("conflicts") else "not_assessed",
    }
    capture = _capture.get()
    seen = set()
    for item in _items(data):
        evidence = evidence_metadata(item)
        if evidence is None or evidence["evidence_id"] in seen:
            continue
        if len(seen) >= 200:
            trace["evidence_truncated"] = True
            break
        seen.add(evidence["evidence_id"])
        trace["evidence"].append(evidence)
        if capture is not None:
            markers = [json.dumps(value, ensure_ascii=False) for key, value in evidence.items()
                       if value and key in {"source_id", "chunk_id", "point_id", "relation_id"}]
            if isinstance(item.get("source"), str):
                markers.append(json.dumps(item["source"], ensure_ascii=False))
            capture._items.append((trace, evidence, json.dumps(item, ensure_ascii=False), markers))
    trace["returned_evidence_ids"] = [item["evidence_id"] for item in trace["evidence"]]
    trace["hit_count"] = len(trace["evidence"])
    if trace["evidence"] and status == "unknown":
        trace["status"] = "hit"
    versions: dict[str, set[str]] = {}
    for item in trace["evidence"]:
        if item["title_sha256"] and item["source_version"]:
            versions.setdefault(item["title_sha256"], set()).add(item["source_version"])
    if trace["conflict_status"] == "not_assessed" and any(len(v) > 1 for v in versions.values()):
        trace["conflict_status"] = "multiple_versions_requires_review"
    if capture is not None:
        capture.calls.append(trace)
    return trace


def observe_model_input(messages: list[dict[str, Any]], *, call_id: str) -> None:
    """Observe exact outgoing text; an ID alone does not prove a complete item arrived.

    This records request preparation, not remote acceptance or model reasoning.
    Link model_call_id to the separate Provider outcome before drawing conclusions.
    """
    capture = _capture.get()
    if capture is None:
        return
    candidates = [message for message in messages if isinstance(message.get("content"), str)
                  and (message.get("role") == "tool" or message["content"].startswith("工具真实执行结果："))]
    deliveries: dict[int, dict[str, Any]] = {}
    for trace, evidence, full_item, markers in capture._items:
        eligible = [message["content"] for message in candidates
                    if message.get("role") != "tool" or message.get("tool_call_id") == trace["tool_call_id"]]
        complete = any(full_item in text for text in eligible)
        locator = complete or any(marker in text for marker in markers for text in eligible)
        if not locator:
            continue
        record = deliveries.setdefault(id(trace), {"model_call_id": call_id, "stage": "request_prepared",
            "complete_evidence_ids": [], "identifier_only_evidence_ids": []})
        record["complete_evidence_ids" if complete else "identifier_only_evidence_ids"].append(evidence["evidence_id"])
    for trace in capture.calls:
        if id(trace) in deliveries:
            trace["model_inputs"].append(deliveries[id(trace)])


def diagnostic_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    allowed = {"keyword", "semantic", "hybrid", "relevance", "newest", "oldest", "course", "source",
               "curriculum", "course_material", "textbook", "reference", "all", "prerequisite", "successor", "related"}
    return {"query_recorded": False, "course_id": safe_id(arguments.get("course_id")),
            "point_id": safe_id(arguments.get("point_id")),
            "filters": {key: value for key in ("mode", "sort", "source_type", "direction")
                        if isinstance(value := arguments.get(key), str) and value in allowed},
            "limits": {key: _number(arguments.get(key)) for key in ("top_k", "min_score", "limit")}}


def scrub_tool_event(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("tool") not in KNOWLEDGE_TOOLS:
        return payload
    safe = {key: value for key, value in payload.items() if key not in {"arguments", "result", "result_preview", "error"}}
    if "arguments" in payload:
        safe["arguments"] = diagnostic_arguments(payload["arguments"] if isinstance(payload["arguments"], dict) else {})
    if payload.get("error"):
        safe["error"] = "knowledge_tool_failed; see structured diagnostics"
    safe["diagnostic_redacted"] = True
    return safe
