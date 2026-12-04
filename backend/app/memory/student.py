"""学生个体记忆：按「学校 + 课程 + 学生」隔离，且必须有证据。

与 ``MemoryManager`` 的 Agent 私有记忆不同，本模块只记录当前学生本人的
学习偏好、知识困难与近期目标。写入时强制要求证据（学习证据、偏好设置、
消息、反馈或学生自述），没有证据的内容不会进入记忆；检索时只返回同校、
同课程、同学生的 active 记忆，从命名空间层面杜绝跨学生读取。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.memory.manager import _recency_score, _similarity, _tokens
from app.models import KnowledgeEvidence, KnowledgePoint, LearnerPreference
from app.services.preference_service import PREFERENCE_LABELS

logger = get_logger(__name__)

STUDENT_MEMORY_TYPES = {"preference", "difficulty", "goal"}
EVIDENCE_TYPES = {
    "knowledge_evidence",
    "learner_preference",
    "message",
    "feedback",
    "self_report",
}
ACTIVE_CONFIDENCE = 0.7
DEDUPE_THRESHOLD = 0.85
MAX_CONTENT_CHARS = 300
MAX_EVIDENCE = 5


def student_namespace(*, school_id: str, course_id: str, student_id: str) -> tuple[str, ...]:
    """学生个体记忆命名空间：学校 → 课程 → 学生，三层隔离。"""
    return ("schools", school_id, "courses", course_id, "students", student_id, "memories")


class StudentMemoryManager:
    """学生个体记忆读写；没有证据不写入，候选记忆不进入上下文。"""

    def __init__(self, store: Any | None = None) -> None:
        self._store = store

    @property
    def store(self) -> Any | None:
        if self._store is not None:
            return self._store
        from app.memory.runtime import memory_runtime

        return memory_runtime.store

    async def _all_items(
        self, *, school_id: str, course_id: str, student_id: str, limit: int = 200
    ) -> list[Any]:
        store = self.store
        if store is None:
            return []
        namespace = student_namespace(
            school_id=school_id, course_id=course_id, student_id=student_id
        )
        try:
            return list(await store.asearch(namespace, limit=limit))
        except Exception as exc:  # noqa: BLE001
            logger.warning("学生记忆检索失败：student=%s error=%s", student_id, exc)
            return []

    @staticmethod
    def _normalize_evidence(evidence: Any) -> list[dict[str, Any]]:
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("学生个体记忆必须提供至少一条证据")
        normalized: list[dict[str, Any]] = []
        for item in evidence[:MAX_EVIDENCE]:
            if not isinstance(item, dict):
                continue
            evidence_type = str(item.get("type") or "")
            ref = str(item.get("ref") or "").strip()
            if evidence_type not in EVIDENCE_TYPES or not ref:
                continue
            normalized.append(
                {
                    "type": evidence_type,
                    "ref": ref[:120],
                    "quote": str(item.get("quote") or "")[:120] or None,
                }
            )
        if not normalized:
            raise ValueError("证据格式不合法：必须包含 type 与 ref")
        return normalized

    async def add(
        self,
        *,
        school_id: str,
        course_id: str,
        student_id: str,
        content: str,
        memory_type: str = "difficulty",
        confidence: float = 0.7,
        evidence: Any,
        keywords: list[str] | None = None,
        source_conversation_id: str | None = None,
    ) -> dict[str, Any] | None:
        if not school_id or not course_id or not student_id:
            raise ValueError("学生个体记忆必须绑定学校、课程与学生")
        if memory_type not in STUDENT_MEMORY_TYPES:
            raise ValueError(f"不支持的学生记忆类型：{memory_type}")
        normalized_evidence = self._normalize_evidence(evidence)
        text = str(content or "").strip()[:MAX_CONTENT_CHARS]
        if len(text) < 4:
            raise ValueError("学生记忆内容过短")
        store = self.store
        if store is None:
            return None
        for item in await self._all_items(
            school_id=school_id, course_id=course_id, student_id=student_id
        ):
            existing = str((item.value or {}).get("content") or "")
            if existing and _similarity(existing, text) >= DEDUPE_THRESHOLD:
                logger.info("学生记忆去重命中：student=%s content=%s", student_id, text[:40])
                return None

        confidence = min(max(float(confidence), 0.0), 1.0)
        now = datetime.now(timezone.utc).isoformat()
        value = {
            "content": text,
            "memory_type": memory_type,
            "confidence": round(confidence, 3),
            "status": "active" if confidence >= ACTIVE_CONFIDENCE else "candidate",
            "keywords": (keywords or sorted(_tokens(text))[:8])[:8],
            "school_id": school_id,
            "course_id": course_id,
            "student_id": student_id,
            "evidence": normalized_evidence,
            "source_conversation_id": source_conversation_id,
            "created_at": now,
            "updated_at": now,
        }
        key = str(uuid.uuid4())
        await store.aput(
            student_namespace(
                school_id=school_id, course_id=course_id, student_id=student_id
            ),
            key,
            value,
        )
        logger.info(
            "写入学生记忆：student=%s course=%s type=%s status=%s",
            student_id,
            course_id,
            memory_type,
            value["status"],
        )
        return {"key": key, **value}

    async def retrieve(
        self,
        *,
        school_id: str,
        course_id: str,
        student_id: str,
        query: str,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """只返回同校、同课程、同学生的 active 记忆。"""
        if not query.strip() or not student_id or not course_id:
            return []
        query_tokens = _tokens(query)
        if not query_tokens:
            return []
        scored: list[tuple[float, dict[str, Any]]] = []
        for item in await self._all_items(
            school_id=school_id, course_id=course_id, student_id=student_id
        ):
            value = item.value or {}
            if value.get("status") != "active":
                continue
            if value.get("student_id") != student_id or value.get("course_id") != course_id:
                # 命名空间之外的脏数据同样拒绝，避免任何跨学生泄漏。
                continue
            content = str(value.get("content") or "")
            if not content:
                continue
            overlap = len(query_tokens & _tokens(content)) / max(len(query_tokens), 1)
            confidence = float(value.get("confidence", 0.5))
            created_at = None
            created_raw = value.get("created_at")
            if isinstance(created_raw, str):
                try:
                    created_at = datetime.fromisoformat(created_raw)
                except ValueError:
                    created_at = None
            score = 0.65 * overlap + 0.2 * confidence + 0.15 * _recency_score(created_at)
            if score < settings.student_memory_retrieval_min_score:
                continue
            scored.append(
                (
                    score,
                    {
                        "key": item.key,
                        "content": content,
                        "memory_type": value.get("memory_type"),
                        "confidence": confidence,
                        "evidence": list(value.get("evidence") or []),
                        "score": round(score, 3),
                    },
                )
            )
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            item
            for _, item in scored[
                : (limit or settings.student_memory_retrieval_limit)
            ]
        ]

    async def list(
        self, *, school_id: str, course_id: str, student_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        rows = [
            {"key": item.key, **(item.value or {})}
            for item in await self._all_items(
                school_id=school_id, course_id=course_id, student_id=student_id
            )
        ]
        rows.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
        return rows[:limit]

    async def delete(
        self, *, school_id: str, course_id: str, student_id: str, key: str
    ) -> bool:
        store = self.store
        if store is None:
            return False
        namespace = student_namespace(
            school_id=school_id, course_id=course_id, student_id=student_id
        )
        if await store.aget(namespace, key) is None:
            return False
        await store.adelete(namespace, key)
        return True

    async def sync_from_evidence(
        self, db, *, school_id: str, student_id: str, course_id: str
    ) -> dict[str, int]:
        """从真实学习证据同步学生记忆：显式偏好 + 重复错误知识点。

        只读取当前学生本人的证据；不读取其他学生数据，不做模型推断。
        """
        created = 0
        preferences = list(
            (
                await db.execute(
                    select(LearnerPreference).where(
                        LearnerPreference.user_id == student_id,
                        LearnerPreference.style != "auto",
                        or_(
                            LearnerPreference.course_id == course_id,
                            LearnerPreference.course_id.is_(None),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in preferences:
            label = PREFERENCE_LABELS.get(row.style, row.style)
            content = f"该学生明确偏好「{label}」；讲解与练习安排应优先按此方式组织。"
            result = await self.add(
                school_id=school_id,
                course_id=course_id,
                student_id=student_id,
                content=content,
                memory_type="preference",
                confidence=0.85,
                evidence=[
                    {
                        "type": "learner_preference",
                        "ref": row.id,
                        "quote": f"style={row.style}",
                    }
                ],
            )
            if result is not None:
                created += 1

        evidence_rows = list(
            (
                await db.execute(
                    select(KnowledgeEvidence)
                    .where(
                        KnowledgeEvidence.school_id == school_id,
                        KnowledgeEvidence.student_id == student_id,
                        KnowledgeEvidence.course_id == course_id,
                        KnowledgeEvidence.correct.is_(False),
                        KnowledgeEvidence.knowledge_point_id.is_not(None),
                    )
                    .order_by(KnowledgeEvidence.occurred_at.desc())
                    .limit(200)
                )
            )
            .scalars()
            .all()
        )
        grouped: dict[str, list[KnowledgeEvidence]] = {}
        for row in evidence_rows:
            grouped.setdefault(str(row.knowledge_point_id), []).append(row)
        for point_id, rows in grouped.items():
            if len(rows) < 2:
                continue
            point = await db.get(KnowledgePoint, point_id)
            if point is None or point.school_id != school_id:
                continue
            content = (
                f"该学生在「{point.name}」上出现 {len(rows)} 次错误证据，"
                "属于需要优先补强的知识点。"
            )
            result = await self.add(
                school_id=school_id,
                course_id=course_id,
                student_id=student_id,
                content=content,
                memory_type="difficulty",
                confidence=0.8,
                evidence=[
                    {
                        "type": "knowledge_evidence",
                        "ref": f"{row.source_table}:{row.source_id}",
                    }
                    for row in rows[:MAX_EVIDENCE]
                ],
            )
            if result is not None:
                created += 1
        return {"created": created, "preference_evidence": len(preferences)}


student_memory_manager = StudentMemoryManager()
