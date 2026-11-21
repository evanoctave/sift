from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def _all_required(schema: dict[str, Any]) -> None:
    schema["required"] = list(schema.get("properties", {}))


class Out(BaseModel):
    """Response-only model: every field is always present, so the generated TS types have no `?`."""

    model_config = ConfigDict(json_schema_extra=_all_required)

Severity = Literal["info", "low", "med", "high", "critical"]
Family = Literal["price", "text", "images", "seller", "history", "item"]
Level = Literal["trusted", "ok", "caution", "high_risk"]


class Signal(Out):
    id: str
    family: Family
    severity: Severity
    weight: float  # points removed from the trust score (negative = reassuring, adds points)
    title: str
    evidence: str  # the exact phrase, image match or number that triggered it
    source: str  # "rule", "history", "llm", ...


class RiskReport(Out):
    trust_score: int = Field(ge=0, le=100)
    level: Level
    signals: list[Signal] = Field(default_factory=list)
    llm_summary: str | None = None
    llm_adjustment: int = 0
    hard_flags: list[str] = Field(default_factory=list)


class MatchResult(Out):
    score: int = Field(ge=0, le=100)
    notes: list[str] = Field(default_factory=list)
    hidden_reason: str | None = None
