from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field


class TurnRecord(BaseModel):
    turn_index: int
    question: str
    executed_sql: str | None = None
    row_count: int | None = None
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    answer_summary: str


class MemoryItem(BaseModel):
    memory_type: str
    title: str
    content: str
    verified_sql: str | None = None


def _approx_tokens(text: str) -> int:
    # Fast, dependency-free heuristic (~4 chars/token)
    return max(1, len(text) // 4)


def _format_turn(turn: TurnRecord, include_rows: bool) -> str:
    parts = [f"Turn {turn.turn_index} Q: {turn.question}"]
    if turn.executed_sql:
        parts.append(f"SQL: {turn.executed_sql}")
    if turn.row_count is not None:
        parts.append(f"Rows returned: {turn.row_count}")
    if include_rows and turn.preview_rows:
        parts.append(f"Preview: {json.dumps(turn.preview_rows[:5], default=str)}")
    parts.append(f"Answer: {turn.answer_summary}")
    return "\n".join(parts)


class ContextCropper:
    """Cropping-based suppression: preserves exact recent turns and trims stale payloads."""

    def __init__(self, max_history_tokens: int = 1800, keep_full_recent_turns: int = 2) -> None:
        self._max_history_tokens = max_history_tokens
        self._keep_full_recent_turns = keep_full_recent_turns

    def build_messages(
        self,
        system_prompt: str,
        memories: list[MemoryItem],
        history: list[TurnRecord],
        current_question: str,
    ) -> list[dict[str, str]]:
        # 1. Stable prefix (KV-cache friendly: system prompt + curated long-term memory)
        memory_block = "\n".join(
            f"- [{m.memory_type}] {m.title}: {m.content}"
            + (f" | SQL: {m.verified_sql}" if m.verified_sql else "")
            for m in memories
        )
        prefix = system_prompt
        if memory_block:
            prefix += f"\n\n## Verified Domain Memory\n{memory_block}"

        messages: list[dict[str, str]] = [{"role": "system", "content": prefix}]

        # 2. Cropping-based suppression over session history (newest -> oldest)
        selected_blocks: list[str] = []
        used_tokens = 0
        total = len(history)

        for idx in range(total - 1, -1, -1):
            is_recent = (total - 1 - idx) < self._keep_full_recent_turns
            block = _format_turn(history[idx], include_rows=is_recent)
            cost = _approx_tokens(block)

            # If even a recent turn exceeds budget, crop its preview_rows first
            if used_tokens + cost > self._max_history_tokens and is_recent:
                block = _format_turn(history[idx], include_rows=False)
                cost = _approx_tokens(block)

            if used_tokens + cost > self._max_history_tokens:
                break

            selected_blocks.append(block)
            used_tokens += cost

        if selected_blocks:
            selected_blocks.reverse()
            messages.append(
                {
                    "role": "assistant",
                    "content": "## Prior Session Context (Cropped)\n"
                    + "\n---\n".join(selected_blocks),
                }
            )

        messages.append({"role": "user", "content": current_question})
        return messages
