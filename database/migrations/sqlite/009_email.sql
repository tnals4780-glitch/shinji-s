CREATE INDEX IF NOT EXISTS results_by_course ON results(course);
CREATE INDEX IF NOT EXISTS requests_by_manual ON publication_requests(manual);
CREATE INDEX IF NOT EXISTS requests_by_requester ON publication_requests(requester);
CREATE INDEX IF NOT EXISTS resets_by_username ON password_resets(username);
