"""Mia 学习证据提取模块（第三轮）。

职责：把真实教学交互转换为结构化学习证据；知识状态计算由后端规则服务完成，
模型不直接修改掌握程度。
"""

from app.learning_extraction.schema import (
    EXTRACTION_JSON_SCHEMA,
    ExtractionResult,
    ConceptMention,
    ExtractionValidationError,
    validate_extraction,
)
from app.learning_extraction.service import (
    ExtractionInput,
    ExtractionOutcome,
    extract_and_store,
)
from app.learning_extraction.state_updater import refresh_states_for_student_course

__all__ = [
    "EXTRACTION_JSON_SCHEMA",
    "ExtractionResult",
    "ConceptMention",
    "ExtractionValidationError",
    "validate_extraction",
    "ExtractionInput",
    "ExtractionOutcome",
    "extract_and_store",
    "refresh_states_for_student_course",
]
