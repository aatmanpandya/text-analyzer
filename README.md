# Text Analyzer

> Run it locally with section 2 in under two minutes, no keys needed. Reviewers: the live app, Swagger and schema links are in the table below; section 6 answers the walkthrough questions.

A logged-in user submits 10 texts (150-250 words each) and gets back one AI analysis of their themes, tone and takeaways, capped at 100 words in code. Every submission is kept in a per-user history.

| What | Where |
|---|---|
| Live app | https://text-analyzer-beige.vercel.app |
| Swagger / OpenAPI | https://text-analyzer-beige.vercel.app/docs (raw spec at `/openapi.json`) |
| DB schema | [`db/schema.sql`](db/schema.sql), upgrades in [`db/migrations/`](db/migrations), ER diagram in section 4 |
| Tests | `pytest` (84 tests) running on SQLite and Postgres in [CI](.github/workflows/tests.yml) |

**Assumptions-** "roughly 200 words" is enforced as 150-250 words per text, counted as runs of non-whitespace (same rule in browser and server). One analysis per submission, generated synchronously; if the AI call fails nothing is saved and the user can retry.

---

## 1. Stack and Why

| Layer | Choice | Reason |
|---|---|---|
| API | FastAPI (Python 3.12) | Validation and Swagger come from the same type hints, so docs cannot drift from code |
| DB | PostgreSQL (Neon free tier) via SQLAlchemy 2; SQLite for local dev | Relational data with real foreign keys and check constraints |
| Auth | bcrypt + JWT in an `httpOnly` cookie | Stateless, and the token is unreadable from JavaScript |
| AI | Groq, `openai/gpt-oss-120b` | Free tier, OpenAI-compatible API, so one `httpx` call and no SDK |
| UI | One static page, vanilla JS, no build step | 3 files the API serves itself, so one deploy and no CORS |
| Hosting | Vercel (auto-detects the FastAPI `app` in `app/main.py`, no config file) | Deploys on every push, no idle sleep; Docker image also provided for any other host |

Deliberately left out- a frontend framework, Alembic, Redis, a task queue. At this size each one adds a moving part without changing the result; section 6 says when each would come in.

---

## 2. Run Locally

```bash
git clone https://github.com/aatmanpandya/text-analyzer.git
cd text-analyzer
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

In `.env` set `JWT_SECRET` to any long string. Then either set `LLM_PROVIDER=fake` (offline, no key) or keep `groq` and add a free key from console.groq.com. Leave `DATABASE_URL` empty to use a local SQLite file.

```bash
uvicorn app.main:app --reload
```

Open http://localhost:8000, sign up, press **Fill with sample texts**, then **Analyze**. Swagger is at http://localhost:8000/docs.

**Tests-**

```bash
pytest -q
```

To run the same suite against Postgres:

```bash
docker run -d --rm --name ta-pg -e POSTGRES_PASSWORD=pg -p 55432:5432 postgres:16-alpine
TEST_DATABASE_URL=postgresql://postgres:pg@localhost:55432/postgres pytest -q
```

To check a live deployment end to end (signup/login, real AI submission, 100-word cap, history, Secure cookie, logout):

```bash
SMOKE_EMAIL=you@example.com SMOKE_PASSWORD=some-password python scripts/smoke.py https://text-analyzer-beige.vercel.app
```

---

## 3. Environment Variables

All secrets come from the environment; `.env` is git-ignored and [`.env.example`](.env.example) lists every key.

| Name | Required | Meaning |
|---|---|---|
| `JWT_SECRET` | yes | Signs session tokens. App refuses to start without it |
| `DATABASE_URL` | prod | Postgres URL (`postgres://` or `postgresql://` both work). Empty means local SQLite |
| `LLM_PROVIDER` | no | `groq` (default) or `fake` |
| `GROQ_API_KEY` | with `groq` | Groq key. Missing key returns `502`, not a crash |
| `GROQ_MODEL` | no | Default `openai/gpt-oss-120b` |
| `COOKIE_SECURE` | prod | `true` behind HTTPS |
| `SUBMISSIONS_PER_HOUR` | no | Per-user limit, default `10` |
| `AI_CALLS_PER_DAY` | no | Real AI calls per day across all users, default `300` |

---

## 4. Database Schema

```mermaid
erDiagram
    users ||--o{ submissions : makes
    submissions ||--|{ submission_items : "has 10"
    submissions ||--|| analyses : "has 1"

    users {
        int id PK
        varchar email UK "lowercased"
        varchar password_hash "bcrypt"
        timestamptz created_at
    }
    submissions {
        int id PK
        int user_id FK "indexed"
        timestamptz created_at "indexed"
    }
    submission_items {
        int id PK
        int submission_id FK
        int position "1-10, unique per submission"
        text content
        int word_count "> 0"
    }
    analyses {
        int id PK
        int submission_id FK "unique, so 1:1"
        text analysis_text
        int word_count "1-100"
        varchar model_used
        varchar input_hash "sha256 of the 10 texts, indexed"
        bool from_cache "true = reused, no AI call"
        timestamptz created_at "indexed"
    }
    rate_events {
        int id PK
        varchar bucket "signup | login_fail_ip | login_fail_email"
        varchar key "IP or email"
        timestamptz created_at
    }
```

The tables follow the suggested schema. What the constraints add-

| Constraint | Protects against |
|---|---|
| `UNIQUE (submission_id, position)` + `CHECK position BETWEEN 1 AND 10` | Duplicate or out-of-range text slots |
| `UNIQUE analyses.submission_id` | Two analyses for one submission |
| `CHECK word_count BETWEEN 1 AND 100` on `analyses` | A future code path skipping the 100-word cap |
| `ON DELETE CASCADE` on every FK | Orphans when a user is deleted |
| Index on `submissions.user_id`, `created_at` | History query is always "my rows, newest first" |
| Index on `analyses.input_hash`, `created_at` | Cache lookup and the daily AI-call count stay index scans |
| Index on `rate_events (bucket, key, created_at)` | Every limit check is one range count |

`analyses` is its own table rather than columns on `submissions` so a re-analysis (another model, a regenerated summary) can be added later by dropping one `UNIQUE`, with no data migration. `word_count` is stored, not computed, so history never re-counts 2,000 words.

`rate_events` stands apart from the other tables on purpose: it is a short-lived counter log (rows older than a day are deleted as new ones arrive), not user data.

The app creates missing tables on startup from [`app/models.py`](app/models.py); [`db/schema.sql`](db/schema.sql) is the current schema as plain SQL, and a test fails if the two drift apart. Changes to existing tables ship as SQL files in [`db/migrations/`](db/migrations) (`002` adds caching and abuse limits; tested by applying it twice to a database built from the first schema and diffing against a fresh one).

---

## 5. API

Full, runnable docs at `/docs`. Every route lists its error responses there.

| Method | Path | Auth | Success | Errors |
|---|---|---|---|---|
| `POST` | `/auth/signup` | - | `201` user + token, sets cookie | `409` email taken, `422` invalid, `429` too many signups from this IP |
| `POST` | `/auth/login` | - | `200` user + token, sets cookie | `401` wrong email or password, `422`, `429` too many failed attempts |
| `POST` | `/auth/logout` | - | `204` clears cookie | - |
| `GET` | `/auth/me` | yes | `200` current user | `401` |
| `POST` | `/submissions` | yes | `201` submission with 10 items and analysis | `401`, `422` (names each bad text), `429` per-user limit, `502` AI failed, `503` daily AI budget used up |
| `GET` | `/submissions?limit=&offset=` | yes | `200` page of summaries, newest first | `401`, `422` |
| `GET` | `/submissions/{id}` | yes | `200` full submission | `401`, `404` (also for other users' ids) |
| `GET` | `/health` | - | `200` | - |

**Trying it in Swagger-** call `/auth/signup` or `/auth/login`; the cookie it sets authenticates the rest. Or press **Authorize** and paste the `access_token`.

---

## 6. Design Notes (walkthrough questions)

**How the 100-word limit is guaranteed-** the prompt asks for under 90 words, but the guarantee is `limit_words()` in [`app/text.py`](app/text.py). It cuts to 100 words, backs up to the last full sentence when that keeps at least half the text, and otherwise ends with `…`. Every analyzer result passes through it, the stored `word_count` is re-counted after the cut, and Postgres rejects anything over 100 as a last line.

**If the AI is slow or fails-** 20 s timeout per attempt, one retry on timeouts, connection errors, `429` and `5xx`; `4xx` errors are not retried. Any failure returns `502` with a readable reason. The AI call happens before any insert, so a failure leaves no half-saved submission, and the browser keeps the 10 texts (session storage) so the user just presses **Try again**.

**Protecting the key and the submit endpoint-** the Groq key exists only in the server environment and never reaches the browser. Each layer closes the hole the previous one leaves, all in [`app/limits.py`](app/limits.py)-

| Layer | Limit | Closes |
|---|---|---|
| Login required | - | Anonymous use of the AI |
| Validation before the AI call | 10 texts, 150-250 words, 5,000 chars each | Junk or oversized input costing an AI call |
| Button disabled while a request is in flight | 1 at a time per tab | Double-click double submits |
| Per user | 10 submissions / hour (`SUBMISSIONS_PER_HOUR`) | One account hammering the AI |
| Identical texts reuse the stored analysis | 0 AI calls for a repeat | Resubmitting the same texts to burn quota |
| Signups per IP | 5 / hour | Farming accounts to multiply the per-user limit |
| Whole service | 300 AI calls / day (`AI_CALLS_PER_DAY`), then `503` | Everything above failing at once: a hard ceiling on what the key can spend |
| Failed logins per IP and per email | 10 / 15 min, then `429` | Password guessing, including from many IPs at one account |

Counters are database rows, not memory, so they hold across Vercel's many short-lived instances without Redis. *Limit-* the IP comes from `X-Forwarded-For`, which Vercel overwrites; behind a proxy that does not, it could be spoofed. *Not covered-* a determined attacker with many IPs can still open accounts at 5 per IP per hour; the daily cap is what bounds the cost in that case. A CAPTCHA on signup would be the next step.

**Auth and token storage-** passwords are hashed with bcrypt (72-byte limit enforced, since bcrypt silently ignores the rest). Login issues a 24 h HS256 JWT in an `httpOnly`, `SameSite=Lax`, `Secure` (in prod) cookie, so page scripts cannot read it and cross-site form posts do not carry it. A `Bearer` header is also accepted for Swagger and scripts. Unknown email and wrong password take the same time and return the same message, so login cannot be used to discover accounts. Logout clears the cookie; the trade-off of stateless JWTs is that a copied token stays valid until it expires.

**At 1 million users-**
1) Add Alembic migrations instead of `create_all`.
2) Move the AI call to a queue (submit returns `202`, the UI polls or streams), so slow model calls stop holding web workers.
3) Move rate counters to Redis; at that volume a row per failed login is too much write traffic.
4) Keyset pagination on `(user_id, created_at)` instead of `OFFSET`.
5) Partition or archive `submission_items`, which grows 10x faster than `submissions`.
6) Token revocation (short access token + refresh token table).

**With another week-** streaming the analysis, a CAPTCHA on signup, a Playwright test of the browser flow (today it is clicked through by hand), and account deletion.

---

## 7. Project Layout

```
app/
  main.py          FastAPI app, routers, static files
  config.py        settings from environment
  db.py, models.py SQLAlchemy engine and tables
  schemas.py       request/response models and validation
  security.py      bcrypt, JWT, current_user dependency
  text.py          word counting and the 100-word cap
  limits.py        every abuse limit (per user, per IP, daily AI budget)
  llm.py           Groq client (timeout, retry) and offline fake
  routes/          auth.py, submissions.py
  static/          index.html, app.js, style.css, samples.json
db/schema.sql      current schema as plain SQL
db/migrations/     upgrades for existing databases
scripts/smoke.py   end-to-end check of a live deployment
tests/             84 tests: auth, limits, cache, submissions, LLM client, word cap, schema drift
Dockerfile
```

---

## 8. Deploy (Vercel + Neon)

1) Create a free Postgres on neon.tech and copy its connection string (the pooled one is fine).
2) Get a free key at console.groq.com.
3) On vercel.com: **Add New > Project**, import this repo, keep the defaults, and add the environment variables below before pressing **Deploy**.

| Name | Value |
|---|---|
| `DATABASE_URL` | Neon connection string |
| `GROQ_API_KEY` | Groq key |
| `JWT_SECRET` | output of `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `COOKIE_SECURE` | `true` |

Tables are created on the first request. Every push to `main` redeploys.
