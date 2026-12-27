import pytest
from pydantic import ValidationError

from datapilot.schemas.plan import (
    AnalysisPlan,
    TaskStep,
)


def test_valid_task_step():
    step = TaskStep(
        id="calculate_revenue",
        task_type="query_sql",
        goal="Calculate quarterly revenue",
    )

    assert step.task_type == "query_sql"


def test_invalid_task_type():
    with pytest.raises(ValidationError):
        TaskStep(
            id="calculate_revenue",
            task_type="marketing_agent",
            goal="Calculate quarterly revenue",
        )


def test_valid_analysis_plan():
    plan = AnalysisPlan(
        question="Investigate quarterly revenue decline",
        steps=[
            TaskStep(
                id="calculate_revenue",
                task_type="query_sql",
                goal="Calculate quarterly revenue",
            )
        ],
    )

    assert len(plan.steps) == 1
    assert plan.steps[0].id == "calculate_revenue"


def test_empty_step_list_is_rejected():
    with pytest.raises(ValidationError):
        AnalysisPlan(
            question="Investigate quarterly revenue decline",
            steps=[],
        )
