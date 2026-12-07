"""Supplementary citation diagnostics; never changes rubric, labels or scores."""
from __future__ import annotations

import re
from typing import Any

from app.core.knowledge_trace import fingerprint, safe_id

_IDS = re.compile(r"\[(source|chunk|point|relation|evidence):([^\]\s]{1,200})\]")
_TITLES = re.compile(r"【来源[:：]\s*([^】]{1,200})】|(?:来源|根据|参见)\s*《([^》]{1,200})》")


def explicit_citations(content: str) -> list[dict[str, Any]]:
    citations = []
    for match in _IDS.finditer(content):
        kind, value = match.groups()
        value = safe_id(value)
        if value is None:
            continue
        page = re.match(r"\s*第\s*(\d+)\s*页", content[match.end():])
        citations.append({"kind": kind, "identifier": value, "page": int(page[1]) if page else None})
    for match in _TITLES.finditer(content):
        title = (match[1] or match[2]).strip()
        page = re.match(r"\s*第\s*(\d+)\s*页", content[match.end():])
        citations.append({"kind": "title", "identifier": fingerprint(title), "page": int(page[1]) if page else None})
    return citations


def _matches(citation: dict[str, Any], evidence: dict[str, Any]) -> bool:
    kind, identifier = citation["kind"], citation["identifier"]
    if kind == "title":
        return identifier in {evidence.get("title_sha256"), evidence.get("source_locator_sha256")}
    field = {"source": "source_id", "chunk": "chunk_id", "point": "point_id", "relation": "relation_id", "evidence": "evidence_id"}[kind]
    return evidence.get(field) == identifier


def audit_citations(messages: list[dict[str, Any]], traces: list[dict[str, Any]],
                   *, source_existence: dict[str, str] | None = None) -> dict[str, Any]:
    existence = source_existence or {}
    references = []
    for index, message in enumerate(messages):
        for citation in explicit_citations(str(message.get("content") or "")):
            pairs = [(trace, evidence) for trace in traces for evidence in trace.get("evidence", []) if _matches(citation, evidence)]
            complete, locator = set(), set()
            for trace, evidence in pairs:
                for model_input in trace.get("model_inputs", []):
                    if evidence["evidence_id"] in model_input.get("complete_evidence_ids", []):
                        complete.add(evidence["evidence_id"])
                    if evidence["evidence_id"] in model_input.get("identifier_only_evidence_ids", []):
                        locator.add(evidence["evidence_id"])
            source_ids = {e.get("source_id") for _, e in pairs if e.get("source_id")}
            if citation["kind"] == "source":
                source_ids.add(citation["identifier"])
            states = {existence[source_id] for source_id in source_ids if source_id in existence}
            source_state = ("exists_in_visible_scope" if "exists_in_visible_scope" in states
                            else "not_found_in_visible_scope" if states == {"not_found_in_visible_scope"}
                            else "not_checked")
            pages = {e.get("page") for _, e in pairs if e.get("page") is not None}
            issues = []
            if not pairs:
                issues.append("not_in_returned_evidence")
            if source_state == "not_found_in_visible_scope":
                issues.append("source_not_found_in_visible_scope")
            if pairs and not complete:
                issues.append("complete_evidence_delivery_unconfirmed")
            if citation["page"] is not None:
                if not pages:
                    issues.append("source_page_missing")
                elif citation["page"] not in pages:
                    issues.append("page_mismatch")
            references.append({**citation, "message_index": index, "agent_id": safe_id(message.get("agent_id")),
                "tool_call_ids": sorted({t["tool_call_id"] for t, _ in pairs if t.get("tool_call_id")}),
                "returned_evidence_ids": sorted({e["evidence_id"] for _, e in pairs}),
                "complete_input_evidence_ids": sorted(complete), "identifier_only_evidence_ids": sorted(locator),
                "source_existence": source_state, "content_alignment": "待专业人员复核",
                "adoption": "无法确认", "attribution_scope": "task_only", "issues": issues})
    conflict_states = {trace.get("conflict_status") for trace in traces}
    return {
        "status": "diagnostic_only", "scoring_unchanged": True,
        "citation_presence": "explicit" if references else "none_detected",
        "citations": references, "adoption": "无法确认", "verification_status": "not_established",
        "conflict_status": ("reported_conflict" if "reported_conflict" in conflict_states
                            else "multiple_versions_requires_review" if "multiple_versions_requires_review" in conflict_states
                            else "not_assessed"),
        "content_alignment": "待专业人员复核",
        "limitations": ["未检测到引用不等于未使用资料；当前只识别明确 ID、来源标记和部分书名引用格式",
            "请求中可见证据不等于模型已采用；需结合 model_call_id 的 Provider 结果核验",
            "引用匹配不证明专业事实正确或来源间没有冲突；本报告不参与评分"],
    }


async def inspect_citations(db, *, user: Any, messages: list[dict[str, Any]],
                            traces: list[dict[str, Any]]) -> dict[str, Any]:
    preliminary = audit_citations(messages, traces)
    source_ids = {ref["identifier"] for ref in preliminary["citations"] if ref["kind"] == "source"}
    referenced = {item for ref in preliminary["citations"] for item in ref["returned_evidence_ids"]}
    source_ids.update(e["source_id"] for trace in traces for e in trace.get("evidence", [])
                      if e.get("source_id") and e["evidence_id"] in referenced)
    if not source_ids or user is None:
        return preliminary
    from sqlalchemy import select
    from app.models import CurriculumVersion, KnowledgePoint, KnowledgeSource
    from app.services.knowledge_search import _source_conditions, build_search_scope
    scope = await build_search_scope(db, user)
    visible = set((await db.execute(
        select(KnowledgeSource.id)
        .outerjoin(CurriculumVersion, KnowledgeSource.curriculum_version_id == CurriculumVersion.id)
        .outerjoin(KnowledgePoint, KnowledgePoint.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.id.in_(source_ids), *_source_conditions(scope, "approved"))
        .distinct()
    )).scalars().all())
    return audit_citations(messages, traces, source_existence={
        source_id: "exists_in_visible_scope" if source_id in visible else "not_found_in_visible_scope"
        for source_id in source_ids})
