from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from datapilot.flows.task_executor import RecoverableStepError, TaskExecutor
from datapilot.schemas.plan import AnalysisPlan, TaskStep


def test_plan_rejects_cycles() -> None:
    with pytest.raises(ValidationError, match="Cyclic dependency"):
        AnalysisPlan(
            question="Compare monthly revenue",
            steps=[
                TaskStep(
                    id="step_a",
                    task_type="inspect_schema",
                    goal="Inspect orders table schema",
                    depends_on=["step_b"],
                ),
                TaskStep(
                    id="step_b",
                    task_type="query_sql",
                    goal="Aggregate monthly revenue",
                    depends_on=["step_a"],
                ),
            ],
        )


def test_plan_rejects_unknown_dependency() -> None:
    with pytest.raises(ValidationError, match="unknown step"):
        AnalysisPlan(
            question="Top 10 products by sales",
            steps=[
                TaskStep(
                    id="query_sales",
                    task_type="query_sql",
                    goal="Query top 10 products by sales",
                    depends_on=["missing_step"],
                ),
            ],
        )


def test_executor_runs_topological_order_and_scopes_context() -> None:
    # Intentionally define steps out of execution order to verify topological sorting
    plan = AnalysisPlan(
        question="Find top customer segment",
        steps=[
            TaskStep(
                id="analyze_top",
                task_type="analyze_data",
                goal="Summarize top revenue segment",
                depends_on=["query_revenue"],
            ),
            TaskStep(
                id="inspect_orders",
                task_type="inspect_schema",
                goal="Inspect orders table columns",
            ),
            TaskStep(
                id="query_revenue",
                task_type="query_sql",
                goal="Aggregate revenue by segment",
                depends_on=["inspect_orders"],
            ),
        ],
    )

    execution_log: list[str] = []
    seen_contexts: dict[str, dict[str, dict[str, Any]]] = {}
    events: list[str] = []

    def inspect_handler(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        execution_log.append(step.id)
        seen_contexts[step.id] = upstream_context
        return {"tables": ["orders"]}

    def query_handler(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        execution_log.append(step.id)
        seen_contexts[step.id] = upstream_context
        return {
            "sql": "SELECT segment, SUM(total) FROM orders GROUP BY segment",
            "row_count": 3,
            "preview_rows": [{"segment": "Enterprise", "sum": 120000}],
        }

    def analyze_handler(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        execution_log.append(step.id)
        seen_contexts[step.id] = upstream_context
        return {"summary": "Enterprise leads with \$120,000."}

    executor = TaskExecutor(
        handlers={
            "inspect_schema": inspect_handler,
            "query_sql": query_handler,
            "analyze_data": analyze_handler,
        },
        event_logger=lambda run_id, event, payload: events.append(event),
    )

    state = executor.run("run-001", plan)

    assert execution_log == ["inspect_orders", "query_revenue", "analyze_top"]
    assert seen_contexts["inspect_orders"] == {}
    assert list(seen_contexts["query_revenue"].keys()) == ["inspect_orders"]
    # Scoped context: analyze_top only receives query_revenue, not inspect_orders
    assert list(seen_contexts["analyze_top"].keys()) == ["query_revenue"]
    assert state.results["query_revenue"].row_count == 3
    assert "plan_started" in events and "plan_finished" in events


def test_executor_recovers_within_retry_budget() -> None:
    plan = AnalysisPlan(
        question="Total active users",
        steps=[
            TaskStep(
                id="query_users",
                task_type="query_sql",
                goal="Count active users from users table",
                max_retries=2,
            ),
        ],
    )

    received_errors: list[str | None] = []

    def flaky_sql_handler(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        received_errors.append(previous_error)
        if previous_error is None:
            raise RecoverableStepError('column "is_active" does not exist')
        return {
            "sql": "SELECT COUNT(*) FROM users WHERE status = 'active'",
            "row_count": 1,
            "preview_rows": [{"count": 42}],
        }

    executor = TaskExecutor(handlers={"query_sql": flaky_sql_handler})
    state = executor.run("run-002", plan)
    result = state.results["query_users"]

    assert result.status == "succeeded"
    assert result.attempts == 2
    assert received_errors == [None, 'column "is_active" does not exist']
    assert result.sql == "SELECT COUNT(*) FROM users WHERE status = 'active'"


def test_executor_skips_downstream_on_failure() -> None:
    plan = AnalysisPlan(
        question="Plot revenue trend",
        steps=[
            TaskStep(
                id="query_trend",
                task_type="query_sql",
                goal="Fetch monthly revenue trend",
                max_retries=1,
            ),
            TaskStep(
                id="analyze_trend",
                task_type="analyze_data",
                goal="Identify growth inflection points",
                depends_on=["query_trend"],
            ),
            TaskStep(
                id="plot_trend",
                task_type="visualize",
                goal="Generate line chart for revenue",
                depends_on=["analyze_trend"],
            ),
        ],
    )

    downstream_called = False

    def always_failing_sql(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        raise RecoverableStepError("syntax error near GROUP BY")

    def downstream_handler(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        nonlocal downstream_called
        downstream_called = True
        return {}

    executor = TaskExecutor(
        handlers={
            "query_sql": always_failing_sql,
            "analyze_data": downstream_handler,
            "visualize": downstream_handler,
        }
    )

    state = executor.run("run-003", plan)

    assert state.results["query_trend"].status == "failed"
    assert state.results["query_trend"].attempts == 2
    assert state.results["analyze_trend"].status
