"""AI 分析归档 Schema 与跨字段证据校验。"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Severity = Literal["INFO", "WARN", "FAIL"]


class AIFinding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    id: str = Field(min_length=1)
    title: str = Field(min_length=1,max_length=80)
    severity: Severity
    detail: str = Field(min_length=1)
    recommendation: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)


class AIEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1)
    args: dict = Field(default_factory=dict)
    data: Any


class AIAnalysis(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    run_id: str = Field(min_length=1)
    generated_at: str = Field(min_length=1)
    source: Literal["deepseek", "rule_fallback"]
    model: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    degraded: bool
    fallback_reason: str | None = None
    severity: Severity
    findings: list[AIFinding] = Field(min_length=2)
    evidence: dict[str, AIEvidence] = Field(min_length=1)
    tool_trace: list[dict] = Field(default_factory=list)
    usage: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def evidence_references_must_exist(self):
        known = set(self.evidence)
        for finding in self.findings:
            unknown = set(finding.evidence_refs) - known
            if unknown:
                raise ValueError(f"unknown_evidence_ref:{sorted(unknown)[0]}")
        return self


def validate_ai_analysis(payload: dict) -> dict:
    return AIAnalysis.model_validate(payload).model_dump(mode="json")
