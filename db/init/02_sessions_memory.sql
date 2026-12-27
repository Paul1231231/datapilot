CREATE TABLE IF NOT EXISTS agent_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'default',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS session_turns (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES agent_sessions(session_id) ON DELETE CASCADE,
    turn_index INT NOT NULL,
    question TEXT NOT NULL,
    executed_sql TEXT,
    row_count INT,
    preview_rows JSONB,
    answer_summary TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (session_id, turn_index)
);

CREATE TABLE IF NOT EXISTS verified_memories (
    id BIGSERIAL PRIMARY KEY,
    memory_type TEXT NOT NULL CHECK (memory_type IN ('sql_pattern', 'glossary', 'table_quirk')),
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    verified_sql TEXT,
    use_count INT NOT NULL DEFAULT 1,
    search_vec TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, ''))
    ) STORED,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_verified_memories_fts
    ON verified_memories USING GIN (search_vec);
z