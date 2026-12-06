-- Upgrades a database created from the first schema (users, submissions,
-- submission_items, analyses). Safe to run twice.
BEGIN;

ALTER TABLE analyses ADD COLUMN IF NOT EXISTS input_hash VARCHAR(64);
ALTER TABLE analyses ADD COLUMN IF NOT EXISTS from_cache BOOLEAN NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS ix_analyses_input_hash ON analyses (input_hash);
CREATE INDEX IF NOT EXISTS ix_analyses_created_at ON analyses (created_at);

CREATE TABLE IF NOT EXISTS rate_events (
    id         SERIAL PRIMARY KEY,
    bucket     VARCHAR(20)  NOT NULL,
    key        VARCHAR(254) NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_rate_events_lookup ON rate_events (bucket, key, created_at);

COMMIT;
