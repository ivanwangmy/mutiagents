from __future__ import annotations

from app.core.logging import get_logger
from app.tools.base import ToolDefinition
from app.tools.builtin import (
    academic_search,
    answer_quality_check,
    calculator,
    citation_verification,
    course_profile_query,
    course_relation_query,
    data_visualization,
    datetime_tool,
    document_export,
    document_reader,
    exercise_generate,
    file_search,
    knowledge_graph_query,
    knowledge_retrieval,
    learning_analytics,
    learning_evidence_query,
    learning_resource_query,
    major_knowledge_search,
    pdf_reader,
    python_sandbox,
    source_comparison,
    spreadsheet_reader,
    statistics_tool,
    text_file_reader,
    unit_converter,
    web_page_reader,
    web_search,
)

logger = get_logger(__name__)


class ToolRegistry:
    """工具注册表：只保存可被后端真实执行的工具定义。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"工具重复注册：{tool.name}")
        tool.validate()
        self._tools[tool.name] = tool

    def audit(self, usage: dict[str, list[str]] | None = None) -> dict:
        """审计工具注册质量与授权覆盖情况。

        usage 为「工具名 -> 可使用它的 Agent 列表」，由调用方从 Agent 配置构建，
        避免工具层反向依赖 Agent 注册表造成循环导入。
        """
        problems: list[dict] = []
        warnings: list[dict] = []
        for tool in self._tools.values():
            try:
                tool.validate()
            except ValueError as exc:
                problems.append({"tool": tool.name, "issue": str(exc)})
            if tool.requires_isolation and not tool.parallel_safe:
                warnings.append(
                    {"tool": tool.name, "issue": "隔离执行工具被标记为不可并行，可能拖慢批量任务"}
                )
            if tool.risk_level == "high" and tool.security_level == "safe":
                warnings.append(
                    {"tool": tool.name, "issue": "高风险工具却声明 safe 安全等级，请复核"}
                )
        if usage is not None:
            for name in self._tools:
                if not usage.get(name):
                    warnings.append({"tool": name, "issue": "未授权给任何 Agent，模型无法调用"})
            for name, agents in usage.items():
                if agents and not self.has(name):
                    problems.append(
                        {
                            "tool": name,
                            "issue": (
                                f"Agent 配置引用了未注册的工具 {name}："
                                f"{', '.join(agents)}"
                            ),
                        }
                    )
        by_category: dict[str, list[str]] = {}
        for tool in self._tools.values():
            by_category.setdefault(tool.category, []).append(tool.name)
        return {
            "ok": not problems,
            "tool_count": len(self._tools),
            "by_category": by_category,
            "problems": problems,
            "warnings": warnings,
        }

    def get(self, name: str) -> ToolDefinition:
        tool = self._tools.get(name)
        if tool is None:
            raise KeyError(name)
        return tool

    def has(self, name: str) -> bool:
        return name in self._tools

    def all(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools)

    def to_openai_tools(self, names: list[str] | None = None) -> list[dict]:
        selected = self._tools.values() if names is None else (
            self._tools[name] for name in names if name in self._tools
        )
        return [tool.to_openai_tool() for tool in selected]


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for module in (
        academic_search,
        answer_quality_check,
        calculator,
        citation_verification,
        course_profile_query,
        course_relation_query,
        datetime_tool,
        document_export,
        document_reader,
        data_visualization,
        exercise_generate,
        file_search,
        knowledge_graph_query,
        knowledge_retrieval,
        learning_analytics,
        learning_evidence_query,
        learning_resource_query,
        major_knowledge_search,
        pdf_reader,
        python_sandbox,
        source_comparison,
        spreadsheet_reader,
        statistics_tool,
        text_file_reader,
        unit_converter,
        web_page_reader,
        web_search,
    ):
        registry.register(module.build_tool())
    logger.info("ToolRegistry 初始化：%s", ", ".join(registry.names()))
    return registry


tool_registry = build_default_registry()
