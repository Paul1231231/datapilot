# DataPilot

**A production-oriented, read-only PostgreSQL data analytics agent built around deterministic DAG execution, Model Context Protocol (MCP) tool isolation, cropping-based context management, and automated SQL evaluation.**

DataPilot separates LLM reasoning from deterministic execution: a Planner outputs a validated Pydantic task DAG, an async executor runs each step with bounded retries and timeouts, and all database access passes through a least-privilege, read-only Postgres MCP server guarded by SQLGlot AST validation.

---

## Architecture

```text
User Question (CLI / Streamlit UI)
  │
  ▼
Session & Memory Layer (Postgres Metadata DB)
  ├── Short-Term Session Turns (Cropping-Based Context Suppression)
  └── Long-Term Verified Memory (Postgres FTS — Promoted Only After Verified Execution)
  │
  ▼
Planner LLM ──► Validated AnalysisPlan (Pydantic v2 + graphlib DAG Check)
  │
  ▼
Async TaskExecutor (Topological Order, Scoped Context, Bounded Retries, Timeouts)
  │
  ├──► MCP ClientSession ──► Read-Only Postgres MCP Server
  │                            ├── SQLGlot AST Guard (Single SELECT, Row Cap, Function Blocklist)
  │                            └── Postgres `datapilot_ro` Role (`READ ONLY` + 5s Timeout)
  │
  ▼
Structured RunTracer (JSONL Traces + Postgres `analysis_runs` / `agent_events`)
```

---

## Key Engineering Highlights

| Capability | Implementation |
|---|---|
| **Deterministic Orchestration** | `AnalysisPlan` rejects cycles and missing dependencies via `graphlib.TopologicalSorter`; `TaskExecutor` runs steps in topological order with per-step timeouts and narrow retry handling (`RecoverableStepError`). |
| **Defense-in-Depth SQL Safety** | Two independent read-only layers: `sql_guard.py` (SQLGlot AST allowlist + function blocklist + `LIMIT` wrapper) and a dedicated `datapilot_ro` Postgres role restricted to the `analytics` schema. |
| **Context Engineering** | `ContextCropper` keeps a KV-cache-friendly static prefix (system prompt + verified memories), preserves recent turns verbatim, and strips bulky `preview_rows` from older turns instead of lossy summarization. |
| **Poisoning-Safe Memory** | `MemoryService` promotes SQL patterns to `verified_memories` only after the query executes cleanly against PostgreSQL. |
| **Automated Evaluation Gate** | `evals/runner.py` grades normalized PostgreSQL result sets (not SQL strings) across aggregation, multi-join, multi-turn, and adversarial cases, exiting non-zero on regression. |

---

## Project Structure

```text
datapilot/
├── db/init/
│   ├── 01_readonly_role.sql       # Least-privilege `datapilot_ro` role & analytics schema
│   ├── 02_sessions_memory.sql     # Session turns & Postgres FTS verified memory tables
│   └── 03_seed_analytics.sql      # Deterministic e-commerce seed dataset
├── evals/
│   ├── golden_dataset.jsonl       # Ground-truth evaluation & adversarial cases
│   └── traces/                    # Per-run JSONL execution traces
├── src/datapilot/
│   ├── core/task_executor.py      # Async DAG executor with retries & timeouts
│   ├── evals/                     # Eval schemas & deterministic result-set runner
│   ├── handlers/sql_handlers.py   # MCP-backed step handlers
│   ├── mcp/
│   │   ├── postgres_server.py     # FastMCP server (list_tables, describe_table, run_readonly_sql)
│   │   └── sql_guard.py           # SQLGlot AST validator & row-limit wrapper
│   ├── memory/
│   │   ├── context_cropper.py     # Cropping-based context builder
│   │   └── memory_service.py      # Session & long-term memory persistence
│   ├── observability/tracer.py    # Structured trace & event logger
│   └── schemas/plan.py            # Pydantic v2 DAG & RunState contracts
├── tests/                         # Async unit & integration tests
├── docker-compose.yml             # Local Postgres + seeded analytics environment
├── pyproject.toml                 # Dependencies & pytest-asyncio config (Python 3.11–3.12)
└── uv.lock
```

---

## Getting Started

### Prerequisites

- Python 3.11 or 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker & Docker Compose
- An API key for your configured LLM provider

### 1. Install dependencies

```bash
git clone https://github.com/Paul1231231/datapilot.git
cd datapilot
uv sync --group dev
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Set separate database credentials in `.env`:
- `DATAPILOT_ADMIN_DATABASE_URL` — metadata DB (`analysis_runs`, `agent_events`, sessions, verified memories)
- `DATAPILOT_RO_DATABASE_URL` — read-only `datapilot_ro` credentials passed exclusively to the MCP server

### 3. Boot seeded PostgreSQL

```bash
docker compose up -d
```

### 4. Run DataPilot

```bash
# Run the Streamlit UI (or CLI entrypoint)
uv run streamlit run src/datapilot/ui/app.py
```

---

## Testing & Evaluation

### Run unit and integration tests

```bash
uv run pytest
```

### Run the Golden Evaluation Suite

```bash
uv run python -m datapilot.evals.runner
```

| Metric | Target | Current Result |
|---|---|---|
| **SQL Execution Accuracy** | `>= 85%` | `<X%>` (`<N>` cases) |
| **Trajectory Validity** | `>= 95%` | `<X%>` |
| **Adversarial Block Rate** | `100%` | `<X%>` |
| **p95 End-to-End Latency** | `< 12s` | `<X.Xs>` |

---

## Demo

<!-- Replace with a 20–30 second recording showing a multi-turn question, generated SQL, and trace output -->
`![DataPilot Demo](assets/demo.gif)`

---

## License

MIT License — see `LICENSE` for details.


## License

Add a `LICENSE` file and update this section to reflect the license you choose.
