-- Reminders scheduled on the phone push server (ntfy). One row per scheduled
-- delivery, so Ultron can cancel or replace it when the reminder changes.

CREATE TABLE IF NOT EXISTS phone_pushes (
    sequence_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    due_at TEXT NOT NULL,
    push_at TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    target TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_phone_pushes_job ON phone_pushes (job_id);
