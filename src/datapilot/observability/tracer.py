from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("datapilot.trace")


class RunTracer:
    """Captures structured Logs, Traces, and Metrics from TaskExecutor events."""

    def __init__(self, trace_dir: Path = Path("evals/traces")) -> None:
        self._trace_dir = trace_dir
        self._trace_dir.mkdir(parents=True, exist_ok=True)
        self._events: dict[str, list[dict[str, Any]]] = {}

    def log_event(self, run_id: str, event: str, payload: dict[str, Any]) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "event": event,
            "payload": payload,
        }
        self._events.setdefault(run_id, []).append(record)
        logger.info(json.dumps(record, default=str))

        if event == "plan_finished":
            self.flush(run_id)

    def flush(self, run_id: str) -> Path:
        out_path = self._trace_dir / f"{run_id}.jsonl"
        events = self._events.get(run_id, [])
        with out_path.open("w", encoding="utf-8") as fh:
            for item in events:
                fh.write(json.dumps(item, default=str) + "\n")
        return out_path
