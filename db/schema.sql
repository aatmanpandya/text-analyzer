-- Text Analyzer schema (PostgreSQL). The app creates the same tables from
-- app/models.py on startup; this file is the reviewable source of truth.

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
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
