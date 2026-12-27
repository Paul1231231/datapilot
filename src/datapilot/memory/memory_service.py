from __future__ import annotations

import json
from typing import Any

import psycopg
from psycopg.rows import dict_row

from datapilot.memory.context_cropper import MemoryItem, TurnRecord
from datapilot.schemas.plan import StepResult


class MemoryService:
    def __init__(self, admin_dsn: str) -> None:
        self._dsn = admin_dsn

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self._dsn, row_factory=dict_row)

    def load_session_turns(self, session_id: str, limit: int = 12) -> list[TurnRecord]:
        query = """
            SELECT turn_index, question, executed_sql, row_count, preview_rows, answer_summary
            FROM session_turns
            WHERE session_id = %s
            ORDER BY turn_index DESC
            LIMIT %s;
        """
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(query, (session_id, limit))
            rows = list(cur.fetchall())
        rows.reverse()
        return [
            TurnRecord(
                turn_index=r["turn_index"],
                question=r["question"],
                executed_sql=r["executed_sql"],
                row_count=r["row_count"],
                preview_rows=r["preview_rows"] or [],
                answer_summary=r["answer_summary"],
            )
            for r in rows
        ]

    def save_turn(self, session_id: str, turn: TurnRecord) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO agent_sessions (session_id) VALUES (%s) ON CONFLICT DO NOTHING;",
                (session_id,),
            )
            cur.execute(
                """
                INSERT INTO session_turns
                    (session_id, turn_index, question, executed_sql, row_count, preview_rows, answer_summary)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s);
                """,
                (
                    session_id,
                    turn.turn_index,
                    turn.question,
                    turn.executed_sql,
                    turn.row_count,
                    json.dumps(turn.preview_rows[:5], default=str),
                    turn.answer_summary,
                ),
            )
            cur.execute(
                "UPDATE agent_sessions SET updated_at = NOW() WHERE session_id = %s;",
                (session_id,),
            )

    def retrieve_memories(self, question: str, limit: int = 5) -> list[MemoryItem]:
        query = """
            SELECT memory_type, title, content, verified_sql
            FROM verified_memories
            WHERE search_vec @@ plainto_tsquery('english', %s)
            ORDER BY ts_rank(search_vec, plainto_tsquery('english', %s)) DESC, use_count DESC
            LIMIT %s;
        """
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(query, (question, question, limit))
            return [MemoryItem(**row) for row in cur.fetchall()]

    def promote_verified_sql(self, question: str, sql_result: StepResult) -> bool:
        """Poisoning guard: only promote SQL that actually succeeded against Postgres."""
        if sql_result.status != "succeeded" or not sql_result.sql or sql_result.row_count is None:
            return False

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO verified_memories (memory_type, title, content, verified_sql)
                VALUES ('sql_pattern', %s, %s, %s);
                """,
                (question[:120], f"Verified query returning {sql_result.row_count} row(s).", sql_result.sql),
            )
        return True
