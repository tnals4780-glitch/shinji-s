CREATE TABLE IF NOT EXISTS media_cleanup (
    asset TEXT PRIMARY KEY NOT NULL,
    queued REAL NOT NULL
);
