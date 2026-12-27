from __future__ import annotations

import json
from typing import Any, Callable, Awaitable, Protocol

from datapilot.flows.task_executor import RecoverableStepError, StepHandler
from datapilot.schemas.plan import TaskStep, TaskType

RECOVERABLE_SQL_MARKERS = (
    "SQL syntax error",
    "Only SELECT queries",
    "Disallowed SQL",
    "does not exist",
    "syntax error at or near",
    "must appear in the GROUP BY",
)


class MCPToolCaller(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


SQLGenerator = Callable[[str, dict[str, Any], str | None], Awaitable[str]]


def _parse_mcp_result(result: Any) -> Any:
    text = result.content[0].text if result.content else ""
    if getattr(result, "isError", False):
        if any(marker in text for marker in RECOVERABLE_SQL_MARKERS):
            raise RecoverableStepError(text)
        raise RuntimeError(f"Fatal MCP tool error: {text}")
    return json.loads(text) if text else {}


def build_mcp_handlers(
    mcp_session: MCPToolCaller,
    generate_sql: SQLGenerator,
) -> dict[TaskType, StepHandler]:
    async def inspect_schema(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        tables_res = await mcp_session.call_tool("list_tables", {})
        tables = _parse_mcp_result(tables_res)
        schemas = {}
        for item in tables:
            desc_res = await mcp_session.call_tool(
                "describe_table", {"table_name": item["table_name"]}
            )
            schemas[item["table_name"]] = _parse_mcp_result(desc_res)
        return {"tables": tables, "schemas": schemas}

    async def query_sql(
        step: TaskStep,
        upstream_context: dict[str, dict[str, Any]],
        previous_error: str | None = None,
    ) -> dict[str, Any]:
        sql = await generate_sql(step.goal, upstream_context, previous_error)
        res = await mcp_session.call_tool("run_readonly_sql", {"sql": sql, "max_rows": 20})
        return _parse_mcp_result(res)

    return {
        "inspect_schema": inspect_schema,
        "query_sql": query_sql,
    }
