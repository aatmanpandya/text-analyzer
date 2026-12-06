import pytest

from app.llm import Analysis, AnalysisError
from tests.conftest import TEN_TEXTS, make_text, signup


def submit(client, texts=TEN_TEXTS):
    return client.post("/submissions", json={"texts": texts})


def test_submit_requires_login(client):
    assert submit(client).status_code == 401


def test_submit_returns_analysis_and_saves_everything(client):
    signup(client)
    r = submit(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert [i["position"] for i in body["items"]] == list(range(1, 11))
    assert all(i["word_count"] == 200 for i in body["items"])
    assert body["analysis"]["model_used"] == "fake"
    assert 0 < body["analysis"]["word_count"] <= 100
    assert client.get(f"/submissions/{body['id']}").json() == body


@pytest.mark.parametrize(
    "texts",
    [
        TEN_TEXTS[:9],
        TEN_TEXTS + [TEN_TEXTS[0]],
        TEN_TEXTS[:9] + [make_text(149)],
        TEN_TEXTS[:9] + [make_text(251)],
        TEN_TEXTS[:9] + [""],
        TEN_TEXTS[:9] + ["x" * 5001],
        TEN_TEXTS[:9] + [make_text(200, "a\x00")],
        TEN_TEXTS[:9] + [123],
        "not a list",
    ],
)
def test_invalid_texts_are_422_and_skip_the_ai(client, analyzer, texts):
    signup(client)
    assert submit(client, texts).status_code == 422
    assert analyzer.calls == 0


def test_word_bounds_are_inclusive(client):
    signup(client)
    texts = [make_text(150)] * 5 + [make_text(250)] * 5
    assert submit(client, texts).status_code == 201


def test_validation_message_names_the_bad_texts(client):
    signup(client)
    texts = TEN_TEXTS[:8] + [make_text(10), make_text(300)]
    msg = submit(client, texts).json()["detail"][0]["msg"]
    assert "text 9 has 10 words" in msg and "text 10 has 300 words" in msg


def test_analysis_over_100_words_is_capped(client, analyzer):
    analyzer.fn = lambda texts: Analysis(text=make_text(100), word_count=100, model="m")
    signup(client)
    assert submit(client).json()["analysis"]["word_count"] == 100


def test_ai_failure_is_502_and_saves_nothing(client, analyzer):
    def fail(texts):
        raise AnalysisError("AI service unavailable (ReadTimeout)")

    analyzer.fn = fail
    signup(client)
    r = submit(client)
    assert r.status_code == 502
    assert "unavailable" in r.json()["detail"]
    assert client.get("/submissions").json()["total"] == 0


def test_history_is_newest_first_and_paginated(client):
    signup(client)
    ids = [submit(client).json()["id"] for _ in range(3)]
    page = client.get("/submissions").json()
    assert [s["id"] for s in page["items"]] == ids[::-1]
    assert page["total"] == 3
    assert "items" not in page["items"][0]  # summaries only
    page = client.get("/submissions?limit=1&offset=1").json()
    assert [s["id"] for s in page["items"]] == [ids[1]]


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "offset=-1", "limit=abc", "offset=99999999999999999999"]
)
def test_bad_pagination_is_422(client, query):
    signup(client)
    assert client.get(f"/submissions?{query}").status_code == 422


def test_empty_history(client):
    signup(client)
    assert client.get("/submissions").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_users_cannot_see_each_others_submissions(client):
    signup(client, email="a@example.com")
    sid = submit(client).json()["id"]
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert client.get(f"/submissions/{sid}").status_code == 404
    assert client.get("/submissions").json()["total"] == 0


@pytest.mark.parametrize("sid", ["999", "abc", "-1", "0", "1.5", "99999999999999999999"])
def test_unknown_submission(client, sid):
    signup(client)
    assert client.get(f"/submissions/{sid}").status_code in (404, 422)


def test_history_and_detail_require_login(client):
    assert client.get("/submissions").status_code == 401
    assert client.get("/submissions/1").status_code == 401


def test_rate_limit_per_user(client, analyzer):
    signup(client)
    for _ in range(3):  # SUBMISSIONS_PER_HOUR=3 in conftest
        assert submit(client).status_code == 201
    r = submit(client)
    assert r.status_code == 429
    assert r.headers["Retry-After"]
    assert analyzer.calls == 1  # the two repeats reused the cached analysis
    client.cookies.clear()
    signup(client, email="other@example.com")
    assert submit(client).status_code == 201


def test_malformed_json_is_422(client):
    signup(client)
    r = client.post("/submissions", content="{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_timestamps_are_utc_with_offset(client):
    user = signup(client)["user"]
    body = submit(client).json()
    for stamp in (user["created_at"], body["created_at"], body["analysis"]["created_at"]):
        assert stamp.endswith("Z") or stamp.endswith("+00:00")


def test_missing_groq_key_is_502_not_500(client):
    from app.llm import GroqAnalyzer, get_analyzer
    from app.main import app

    app.dependency_overrides[get_analyzer] = lambda: GroqAnalyzer("", "m")
    signup(client)
    r = submit(client)
    assert r.status_code == 502
    assert "GROQ_API_KEY" in r.json()["detail"]


def test_identical_texts_reuse_analysis_without_ai_call(client, analyzer):
    signup(client)
    first = submit(client).json()
    second = submit(client).json()
    assert analyzer.calls == 1
    assert first["analysis"]["from_cache"] is False
    assert second["analysis"]["from_cache"] is True
    assert second["analysis"]["analysis_text"] == first["analysis"]["analysis_text"]
    assert second["id"] != first["id"]  # still its own submission in history


def test_cache_is_shared_across_users_but_different_texts_miss(client, analyzer):
    signup(client, email="a@example.com")
    submit(client)
    client.cookies.clear()
    signup(client, email="b@example.com")
    assert submit(client).json()["analysis"]["from_cache"] is True
    other = TEN_TEXTS[:9] + [make_text(200, "different")]
    assert submit(client, other).json()["analysis"]["from_cache"] is False
    assert analyzer.calls == 2


def test_daily_ai_budget_blocks_new_ai_calls_but_not_cached(client, analyzer, monkeypatch):
    import dataclasses

    from app import limits

    monkeypatch.setattr(limits, "settings", dataclasses.replace(limits.settings, ai_calls_per_day=1))
    signup(client)
    assert submit(client).status_code == 201
    r = submit(client, TEN_TEXTS[:9] + [make_text(200, "new")])
    assert r.status_code == 503
    assert "daily" in r.json()["detail"]
    assert submit(client).status_code == 201  # identical texts: cached, no budget used
    assert analyzer.calls == 1
