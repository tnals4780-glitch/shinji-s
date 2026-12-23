CREATE TABLE IF NOT EXISTS approved_snapshots (
    manual TEXT NOT NULL REFERENCES manuals(id),
    revision INTEGER NOT NULL,
    outline TEXT NOT NULL,
    created REAL NOT NULL,
    PRIMARY KEY (manual, revision)
);

INSERT OR IGNORE INTO approved_snapshots(manual, revision, outline, created)
SELECT id, revision, outline, COALESCE(reviewed, created)
FROM manuals WHERE status='approved';

CREATE TABLE IF NOT EXISTS publication_requests (
    id TEXT PRIMARY KEY,
    manual TEXT NOT NULL REFERENCES manuals(id),
    revision INTEGER NOT NULL,
    requester TEXT NOT NULL REFERENCES users(username),
    status TEXT NOT NULL CHECK(status IN ('pending','fulfilled','superseded')),
    created REAL NOT NULL,
    course TEXT REFERENCES courses(id),
    FOREIGN KEY(manual, revision) REFERENCES approved_snapshots(manual, revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_request
    ON publication_requests(manual, revision, requester) WHERE status='pending';
