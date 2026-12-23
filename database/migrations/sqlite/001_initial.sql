CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, digest TEXT NOT NULL, role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS manuals (
    id TEXT PRIMARY KEY, family TEXT NOT NULL, version TEXT NOT NULL,
    process TEXT NOT NULL, filename TEXT NOT NULL, source BLOB NOT NULL,
    sections TEXT NOT NULL, outline TEXT NOT NULL, assets TEXT NOT NULL,
    status TEXT NOT NULL, mode TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '', created REAL NOT NULL, reviewed REAL,
    UNIQUE(family, version)
);
CREATE TABLE IF NOT EXISTS courses (
    id TEXT PRIMARY KEY, manual TEXT NOT NULL REFERENCES manuals(id),
    revision INTEGER NOT NULL, status TEXT NOT NULL, body TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '', created REAL NOT NULL, generated REAL, published REAL
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL REFERENCES users(username),
    course TEXT NOT NULL REFERENCES courses(id), kind TEXT NOT NULL,
    score INTEGER NOT NULL, total INTEGER NOT NULL, details TEXT NOT NULL, created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS courses_by_manual ON courses(manual);
CREATE INDEX IF NOT EXISTS manuals_by_family ON manuals(family, created);
CREATE INDEX IF NOT EXISTS results_by_user ON results(username, created);
