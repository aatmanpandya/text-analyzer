import os

# Settings are read at import time, so set them before importing the app.
os.environ.update(
    DATABASE_URL="sqlite://",  # the app module's own engine; tests use db_session below
    JWT_SECRET="test-secret",
    LLM_PROVIDER="fake",
    SUBMISSIONS_PER_HOUR="3",
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import _database_url
from app.db import Base, get_db
from app.llm import fake_analyzer, get_analyzer
from app.main import app


# Set TEST_DATABASE_URL to run the suite against Postgres (see README).
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture
def db_session():
    if TEST_DATABASE_URL:
        engine = create_engine(_database_url(TEST_DATABASE_URL))
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    yield Session
    engine.dispose()


@pytest.fixture
def analyzer():
    """Swap in a different analyzer per test by setting analyzer.fn."""
    class Holder:
        fn = staticmethod(fake_analyzer)
        calls = 0

        def __call__(self, texts):
            Holder.calls += 1
            return self.fn(texts)

    return Holder()


@pytest.fixture
def client(db_session, analyzer):
    def override_db():
        with db_session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_analyzer] = lambda: analyzer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_text(words: int, word: str = "word") -> str:
    return " ".join([word] * words)


TEN_TEXTS = [make_text(200, f"w{i}") for i in range(10)]


def signup(client, email="a@example.com", password="password123"):
    r = client.post("/auth/signup", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()
