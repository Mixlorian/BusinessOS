CREATE TABLE IF NOT EXISTS control (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    stopped INTEGER NOT NULL DEFAULT 0,
    generation INTEGER NOT NULL DEFAULT 0
);
INSERT OR IGNORE INTO control (id) VALUES (1);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL,
    prompt TEXT NOT NULL,
    priority INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'running', 'succeeded', 'failed', 'blocked', 'cancelled')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL CHECK (max_attempts >= 1),
    timeout INTEGER NOT NULL CHECK (timeout >= 1),
    retry_delay INTEGER NOT NULL CHECK (retry_delay >= 0),
    available_at REAL NOT NULL DEFAULT 0,
    lease_until REAL,
    generation INTEGER,
    result TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS task_queue ON tasks (state, priority DESC, id);

CREATE TABLE IF NOT EXISTS dependencies (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    prerequisite INTEGER NOT NULL REFERENCES tasks(id),
    PRIMARY KEY (task_id, prerequisite),
    CHECK (task_id != prerequisite)
);

CREATE TABLE IF NOT EXISTS memory (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    timestamp REAL NOT NULL,
    kind TEXT NOT NULL,
    task_id INTEGER REFERENCES tasks(id),
    detail TEXT NOT NULL
);
