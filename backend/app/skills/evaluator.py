"""Skill Evaluator：对 Skill 结构化结果做机器校验。

只校验「结构与执行证据」，不判断事实是否正确：
- output_schema 与必填字段；
- 质量规则（required_field / min_items / min_length / required_any）；
- required_tools 是否真实执行成功。

无法通过时返回 failed / incomplete，并给出可修复问题；是否允许继续修复
由调用方根据 repair_attempts 与配置决定，禁止无限重试。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jsonschema import ValidationError, validate

from app.agents.config import SkillSpec
from app.core.config import settings
from app.skills.executor import SkillRun


@dataclass(slots=True)
class EvaluationIssue:
    kind: str
    field: str
    message: str

    def to_payload(self) -> dict[str, Any]:
        return {"kind": self.kind, "field": self.field, "message": self.message}


@dataclass(slots=True)
class EvaluationResult:
    skill: str
    status: str
    issues: list[EvaluationIssue] = field(default_factory=list)
    checked_fields: list[str] = field(default_factory=list)
    evidence_ok: bool = True
    repair_attempts: int = 0
    retry_allowed: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "skill": self.skill,
            "status": self.status,
            "issues": [item.to_payload() for item in self.issues],
            "checked_fields": self.checked_fields,
            "evidence_ok": self.evidence_ok,
            "repair_attempts": self.repair_attempts,
            "retry_allowed": self.retry_allowed,
            "note": (
                "结构校验通过，但不代表事实正确；事实仍需来源或工具证据支持。"
                if self.status == "passed"
                else "未通过机器校验，请按 issues 修复后再提交。"
            ),
        }


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


class SkillEvaluator:
    def evaluate(
        self,
        skill: SkillSpec,
        result: Any,
        *,
        run: SkillRun | None = None,
        repair_attempts: int = 0,
    ) -> EvaluationResult:
        properties = list((skill.output_schema.get("properties") or {}).keys())
        required_fields = [
            str(item) for item in (skill.output_schema.get("required") or properties)
        ]
        issues: list[EvaluationIssue] = []
        evidence_ok = True

        if not isinstance(result, dict) or not result:
            return EvaluationResult(
                skill=skill.name,
                status="incomplete",
                issues=[
                    EvaluationIssue(
                        kind="missing_result",
                        field="result",
                        message="尚未提交结构化结果，不能认定 Skill 执行成功",
                    )
                ],
                checked_fields=required_fields,
                repair_attempts=repair_attempts,
                retry_allowed=repair_attempts < settings.skill_repair_attempts,
            )

        try:
            validate(instance=result, schema=skill.output_schema)
        except ValidationError as exc:
            path = ".".join(str(item) for item in exc.absolute_path) or "result"
            issues.append(
                EvaluationIssue(
                    kind="schema",
                    field=path,
                    message=exc.message,
                )
            )

        for name in required_fields:
            if _empty(result.get(name)):
                issues.append(
                    EvaluationIssue(
                        kind="required_field",
                        field=name,
                        message=f"缺少必要字段或内容为空：{name}",
                    )
                )

        issues.extend(self._check_quality_rules(skill, result))

        if skill.required_tools:
            executed = set(run.executed_tools) if run else set()
            missing = [name for name in skill.required_tools if name not in executed]
            if missing:
                evidence_ok = False
                issues.append(
                    EvaluationIssue(
                        kind="tool_evidence",
                        field="required_tools",
                        message="缺少真实工具执行证据：" + "、".join(missing),
                    )
                )

        if not issues:
            status = "passed"
        elif any(item.kind == "tool_evidence" for item in issues):
            status = "incomplete"
        else:
            status = "failed"

        return EvaluationResult(
            skill=skill.name,
            status=status,
            issues=issues,
            checked_fields=required_fields,
            evidence_ok=evidence_ok,
            repair_attempts=repair_attempts,
            retry_allowed=(
                status != "passed"
                and repair_attempts < settings.skill_repair_attempts
            ),
        )

    @staticmethod
    def _check_quality_rules(
        skill: SkillSpec, result: dict[str, Any]
    ) -> list[EvaluationIssue]:
        issues: list[EvaluationIssue] = []
        for rule in skill.quality_rules:
            rule_type = rule.get("type")
            message = str(rule.get("message") or rule_type or "质量规则未通过")
            if rule_type == "required_any":
                fields = [str(item) for item in rule.get("fields") or []]
                if fields and all(_empty(result.get(name)) for name in fields):
                    issues.append(
                        EvaluationIssue(
                            kind="quality_rule",
                            field="、".join(fields),
                            message=message,
                        )
                    )
                continue
            field = str(rule.get("field") or "")
            value = result.get(field)
            if rule_type == "required_field":
                if _empty(value):
                    issues.append(
                        EvaluationIssue(kind="quality_rule", field=field, message=message)
                    )
            elif rule_type == "min_items":
                minimum = int(rule.get("min") or 1)
                if not isinstance(value, list) or len(value) < minimum:
                    issues.append(
                        EvaluationIssue(kind="quality_rule", field=field, message=message)
                    )
            elif rule_type == "min_length":
                minimum = int(rule.get("min") or 1)
                if not isinstance(value, str) or len(value.strip()) < minimum:
                    issues.append(
                        EvaluationIssue(kind="quality_rule", field=field, message=message)
                    )
        return issues


skill_evaluator = SkillEvaluator()
