from __future__ import annotations

import asyncio
import inspect
import time
from typing import Any, Awaitable, Callable, Protocol

from datapilot.schemas.plan import AnalysisPlan, RunState, StepResult, TaskStep, TaskType


class RecoverableStepError(Exception):
    """Raised on LLM-fixable errors (e.g., SQLGlot validation, Postgres syntax/column errors)."""


class StepHandler(Protocol):
    async def __call__(
        self,
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]: ...


EventLogger = Callable[[str, str, dict[str, Any]], Any | Awaitable[Any]]


class TaskExecutor:
    def __init__(
        self,
        handlers: dict[TaskType, StepHandler],
        event_logger: EventLogger | None = None,
        step_timeout_s: float = 60.0,
    ) -> None:
        self._handlers = handlers
        self._event_logger = event_logger
        self._step_timeout_s = step_timeout_s

    async def _log(self, run_id: str, event: str, payload: dict[str, Any]) -> None:
        if self._event_logger is None:
            return
        maybe_coro = self._event_logger(run_id, event, payload)
        if inspect.isawaitable(maybe_coro):
            await maybe_coro

    async def run(self, run_id: str, plan: AnalysisPlan) -> RunState:
        state = RunState(run_id=run_id, plan=plan)
        await self._log(
            run_id,
            "plan_started",
            {"question": plan.question, "step_count": len(plan.steps)},
        )

        for step in plan.execution_order():
            failed_deps = [
                dep
                for dep in step.depends_on
                if dep not in state.results or state.results[dep].status != "succeeded"
            ]
            if failed_deps:
                result = StepResult(
                    step_id=step.id,
                    status="skipped",
                    error=f"Skipped because upstream step(s) did not succeed: {failed_deps}",
                )
                state.results[step.id] = result
                await self._log(run_id, "step_skipped", result.model_dump())
                continue

            result = await self._execute_with_retries(run_id, step, state.context_for(step))
            state.results[step.id] = result

        await self._log(
            run_id,
            "plan_finished",
            {"statuses": {sid: res.status for sid, res in state.results.items()}},
        )
        return state

    async def _execute_with_retries(
        self,
        run_id: str,
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
    ) -> StepResult:
        handler = self._handlers.get(step.task_type)
        if handler is None:
            result = StepResult(
                step_id=step.id,
                status="failed",
                error=f"No handler registered for task_type='{step.task_type}'",
            )
            await self._log(run_id, "step_failed", result.model_dump())
            return result

        start = time.perf_counter()
        last_error: str | None = None
        max_attempts = step.max_retries + 1

        for attempt in range(1, max_attempts + 1):
            await self._log(
                run_id,
                "step_attempt",
                {"step_id": step.id, "task_type": step.task_type, "attempt": attempt},
            )
            try:
                output = await asyncio.wait_for(
                    handler(step, upstream_context, previous_error=last_error),
                    timeout=self._step_timeout_s,
                )
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                result = StepResult(
                    step_id=step.id,
                    status="succeeded",
                    output=output,
                    sql=output.get("sql"),
                    row_count=output.get("row_count"),
                    attempts=attempt,
                    duration_ms=elapsed_ms,
                )
                await self._log(run_id, "step_succeeded", result.model_dump())
                return result

            except asyncio.CancelledError:
                raise

            except TimeoutError:
                last_error = f"Step '{step.id}' timed out after {self._step_timeout_s}s"
                await self._log(
                    run_id,
                    "step_retryable_error",
                    {"step_id": step.id, "attempt": attempt, "error": last_error},
                )

            except RecoverableStepError as exc:
                last_error = str(exc)
                await self._log(
                    run_id,
                    "step_retryable_error",
                    {"step_id": step.id, "attempt": attempt, "error": last_error},
                )

            except Exception as exc:
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                result = StepResult(
                    step_id=step.id,
                    status="failed",
                    attempts=attempt,
                    error=f"Fatal error: {exc}",
                    duration_ms=elapsed_ms,
                )
                await self._log(run_id, "step_failed", result.model_dump())
                return result

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        result = StepResult(
            step_id=step.id,
            status="failed",
            attempts=max_attempts,
            error=f"Exhausted {max_attempts} attempts. Last error: {last_error}",
            duration_ms=elapsed_ms,
        )
        await self._log(run_id, "step_failed", result.model_dump())
        return result
