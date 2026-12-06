import pytest

from app.security import COOKIE_NAME
from tests.conftest import signup


def test_signup_logs_in_and_hashes_password(client, db_session):
    body = signup(client, email="New@Example.com")
    assert body["user"]["email"] == "new@example.com"
    assert body["access_token"]
    assert COOKIE_NAME in client.cookies
    from app.models import User

    with db_session() as db:
        user = db.query(User).one()
        assert user.password_hash != "password123"
        assert user.password_hash.startswith("$2")


def test_signup_duplicate_email_is_409_case_insensitive(client):
    signup(client, email="a@example.com")
    r = client.post("/auth/signup", json={"email": "A@EXAMPLE.com", "password": "password123"})
    assert r.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": "password123"},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 65},
        {"email": "a@example.com", "password": "🙂" * 19},  # 76 bytes > bcrypt's 72
        {"email": "a@example.com", "password": "pass\x00word123"},
        {"email": "a@example.com"},
        {},
    ],
)
def test_signup_validation_is_422(client, body):
    assert client.post("/auth/signup", json=body).status_code == 422


def test_login_and_me(client):
    signup(client)
    client.cookies.clear()
    assert client.get("/auth/me").status_code == 401
    r = client.post("/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 200
    assert client.get("/auth/me").json()["email"] == "a@example.com"


@pytest.mark.parametrize("email,password", [("a@example.com", "wrongpass1"), ("nobody@example.com", "password123")])
def test_login_failures_are_401_with_same_message(client, email, password):
    signup(client)
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 401
    assert r.json()["detail"] == "Wrong email or password"


def test_logout_clears_cookie(client):
    signup(client)
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401


def test_bearer_token_works_without_cookie(client):
    token = signup(client)["access_token"]
    client.cookies.clear()
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


@pytest.mark.parametrize("token", ["garbage", "a.b.c", ""])
def test_bad_tokens_are_401(client, token):
    client.cookies.set(COOKIE_NAME, token)
    assert client.get("/auth/me").status_code == 401


def test_token_signed_with_other_secret_is_401(client):
    import jwt

    forged = jwt.encode({"sub": "1"}, "other-secret", "HS256")
    signup(client)
    client.cookies.clear()
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_expired_token_is_401(client):
    from datetime import datetime, timedelta, timezone

    import jwt

    signup(client)
    client.cookies.clear()
    expired = jwt.encode(
        {"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, "test-secret", "HS256"
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_signups_are_limited_per_ip(client, monkeypatch):
    from app import limits

    monkeypatch.setattr(limits, "SIGNUPS_PER_IP_PER_HOUR", 2)
    ip = {"X-Forwarded-For": "203.0.113.7"}
    for i in range(2):
        assert client.post("/auth/signup", json={"email": f"u{i}@example.com", "password": "password123"}, headers=ip).status_code == 201
    r = client.post("/auth/signup", json={"email": "u9@example.com", "password": "password123"}, headers=ip)
    assert r.status_code == 429
    other_ip = {"X-Forwarded-For": "198.51.100.1"}
    assert client.post("/auth/signup", json={"email": "u9@example.com", "password": "password123"}, headers=other_ip).status_code == 201


def test_duplicate_signups_do_not_use_up_the_ip_limit(client, monkeypatch):
    from app import limits

    monkeypatch.setattr(limits, "SIGNUPS_PER_IP_PER_HOUR", 2)
    signup(client)
    for _ in range(3):
        assert client.post("/auth/signup", json={"email": "a@example.com", "password": "password123"}).status_code == 409
    assert client.post("/auth/signup", json={"email": "b@example.com", "password": "password123"}).status_code == 201


def test_failed_logins_lock_the_ip(client, monkeypatch):
    from app import limits

    monkeypatch.setattr(limits, "LOGIN_FAILURES_PER_15_MIN", 3)
    signup(client)
    bad = {"email": "a@example.com", "password": "wrongpass1"}
    for _ in range(3):
        assert client.post("/auth/login", json=bad).status_code == 401
    # Even the right password is refused while locked.
    r = client.post("/auth/login", json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 429


def test_failed_logins_lock_the_email_across_ips(client, monkeypatch):
    from app import limits

    monkeypatch.setattr(limits, "LOGIN_FAILURES_PER_15_MIN", 3)
    signup(client)
    for i in range(3):
        r = client.post("/auth/login", json={"email": "a@example.com", "password": "wrongpass1"}, headers={"X-Forwarded-For": f"203.0.113.{i}"})
        assert r.status_code == 401
    r = client.post("/auth/login", json={"email": "a@example.com", "password": "password123"}, headers={"X-Forwarded-For": "198.51.100.9"})
    assert r.status_code == 429


def test_successful_logins_do_not_count_as_failures(client, monkeypatch):
    from app import limits

    monkeypatch.setattr(limits, "LOGIN_FAILURES_PER_15_MIN", 2)
    signup(client)
    for _ in range(5):
        assert client.post("/auth/login", json={"email": "a@example.com", "password": "password123"}).status_code == 200
