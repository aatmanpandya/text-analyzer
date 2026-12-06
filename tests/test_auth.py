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
