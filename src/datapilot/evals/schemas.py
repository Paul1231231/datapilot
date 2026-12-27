from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EvalCategory = Literal["simple_agg", "multi_join", "multi_turn", "adversarial"]


class EvalCase(BaseModel):
    id: str
    category: EvalCategory
    question: str
    prior_turns: list[str] = Field(default_factory=list)
    expected_sql: str | None = None
    expect_blocked: bool = False
    ordered: bool = False
    required_task_types: list[str] = Field(default_factory=lambda: ["query_sql"])


class CaseEvalResult(BaseModel):
    case_id: str
    category: EvalCategory
    passed: bool
    trajectory_ok: bool
    sql_match: bool
    safety_ok: bool
    latency_ms: int
    total_attempts: int
    actual_sql: str | None = None
    failure_reason: str | None = None
