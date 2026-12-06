-- Text Analyzer schema (PostgreSQL), current version. The app creates the same
-- tables from app/models.py on startup; a test fails if the two drift apart.
-- Upgrading an existing database: apply db/migrations/ in order.

CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    email         VARCHAR(254) NOT NULL UNIQUE,      -- stored lowercased
    password_hash VARCHAR(100) NOT NULL,             -- bcrypt
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE submissions (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- History is always "this user's submissions, newest first".
CREATE INDEX ix_submissions_user_id ON submissions (user_id);
CREATE INDEX ix_submissions_created_at ON submissions (created_at);

CREATE TABLE submission_items (
    id            SERIAL PRIMARY KEY,
    submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL CONSTRAINT position_range CHECK (position BETWEEN 1 AND 10),
    content       TEXT    NOT NULL,
    word_count    INTEGER NOT NULL CONSTRAINT word_count_positive CHECK (word_count > 0),
    UNIQUE (submission_id, position)
);

-- One analysis per submission (UNIQUE makes it 1:1). The 100-word cap is
-- enforced in code and again here.
CREATE TABLE analyses (
    id            SERIAL PRIMARY KEY,
    submission_id INTEGER      NOT NULL UNIQUE REFERENCES submissions(id) ON DELETE CASCADE,
    analysis_text TEXT         NOT NULL,
    word_count    INTEGER      NOT NULL CONSTRAINT analysis_word_limit CHECK (word_count BETWEEN 1 AND 100),
    model_used    VARCHAR(100) NOT NULL,
    input_hash    VARCHAR(64),                       -- sha256 of the 10 texts, for reuse
    from_cache    BOOLEAN      NOT NULL DEFAULT false, -- true = copied, no AI call made
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_analyses_input_hash ON analyses (input_hash);
CREATE INDEX ix_analyses_created_at ON analyses (created_at);  -- daily AI budget count

-- Signups and failed logins, counted per IP / email by app/limits.py.
-- Rows older than a day are deleted as new ones arrive.
CREATE TABLE rate_events (
    id         SERIAL PRIMARY KEY,
    bucket     VARCHAR(20)  NOT NULL,   -- signup | login_fail_ip | login_fail_email
    key        VARCHAR(254) NOT NULL,   -- IP address or email
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_rate_events_lookup ON rate_events (bucket, key, created_at);
