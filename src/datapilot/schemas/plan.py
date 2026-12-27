from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

TaskType = Literal["inspect_schema", "query_sql", "analyze_data", "visualize"]
StepStatus = Literal["pending", "running", "succeeded", "failed", "skipped"]


class TaskStep(BaseModel):
    id: str = Field(..., pattern=r"^[a-z0-9_]{2,32}$", description="Unique snake_case step ID")
    task_type: TaskType
    goal: str = Field(..., min_length=5, max_length=300)
    depends_on: list[str] = Field(default_factory=list)
    max_retries: int = Field(default=2, ge=0, le=3)


class AnalysisPlan(BaseModel):
    question: str = Field(..., min_length=3)
    steps: list[TaskStep] = Field(..., min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_dag(self) -> AnalysisPlan:
        ids = [s.id for s in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate step IDs found in AnalysisPlan.")

        id_set = set(ids)
        graph: dict[str, set[str]] = {}
        for step in self.steps:
            missing = [dep for dep in step.depends_on if dep not in id_set]
            if missing:
                raise ValueError(f"Step '{step.id}' depends on unknown step(s): {missing}")
            if step.id in step.depends_on:
                raise ValueError(f"Step '{step.id}' cannot depend on itself.")
            graph[step.id] = set(step.depends_on)

        try:
            # Validates acyclicity deterministically using Python's stdlib
            list(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            raise ValueError(f"Cyclic dependency detected in AnalysisPlan: {exc}") from exc

        return self

    def execution_order(self) -> list[TaskStep]:
        step_map = {s.id: s for s in self.steps}
        graph = {s.id: set(s.depends_on) for s in self.steps}
        return [step_map[sid] for sid in TopologicalSorter(graph).static_order()]


class StepResult(BaseModel):
    step_id: str
    status: StepStatus
    output: dict[str, Any] = Field(default_factory=dict)
    sql: str | None = None
    row_count: int | None = None
    attempts: int = 0
    error: str | None = None
    duration_ms: int = 0


class RunState(BaseModel):
    run_id: str
    plan: AnalysisPlan
    results: dict[str, StepResult] = Field(default_factory=dict)

    def context_for(self, step: TaskStep) -> dict[str, dict[str, Any]]:
        """Expose only upstream dependency outputs to keep context compact."""
        return {
            dep_id: self.results[dep_id].output
            for dep_id in step.depends_on
            if dep_id in self.results and self.results[dep_id].status == "succeeded"
        }
