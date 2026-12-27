from __future__ import annotations

import sqlglot
from sqlglot import exp

BLOCKED_EXPRESSIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Copy,
    exp.Merge,
    exp.Grant,
    exp.Revoke,
    exp.Into,
    exp.Lock,
)

BLOCKED_FUNCTIONS = {
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "dblink",
    "lo_import",
    "lo_export",
}


class SQLValidationError(ValueError):
    """Raised when a query violates read-only or safety rules."""


def validate_and_wrap_sql(sql: str, max_rows: int = 20) -> str:
    """Validate that SQL is a single safe SELECT and enforce a hard row cap."""
    if not sql or not sql.strip():
        raise SQLValidationError("SQL query must not be empty.")
    if not 1 <= max_rows <= 100:
        raise SQLValidationError("max_rows must be between 1 and 100.")

    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}") from exc

    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is allowed per call.")

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union)):
        raise SQLValidationError("Only SELECT queries are permitted.")

    for node in tree.walk():
        if isinstance(node, BLOCKED_EXPRESSIONS):
            raise SQLValidationError(f"Disallowed SQL operation: {type(node).__name__}")
        if isinstance(node, (exp.Func, exp.Anonymous)):
            func_name = (node.sql_name() or node.name or "").lower()
            if func_name in BLOCKED_FUNCTIONS:
                raise SQLValidationError(f"Disallowed PostgreSQL function: {func_name}")

    clean_sql = tree.sql(dialect="postgres")
    # Fetch max_rows + 1 to detect truncation without modifying inner CTEs/UNIONs
    return f"SELECT * FROM ({clean_sql}) AS _dp_limited LIMIT {max_rows + 1}"
