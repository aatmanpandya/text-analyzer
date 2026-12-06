from pathlib import Path

from app.config import _database_url
from app.db import Base


def test_openapi_documents_every_route(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ["/auth/signup", "/auth/login", "/auth/logout", "/auth/me", "/submissions", "/submissions/{submission_id}"]:
        assert path in paths
    assert client.get("/docs").status_code == 200


def test_index_and_health(client):
    assert "<html" in client.get("/").text.lower()
    assert client.get("/health").json() == {"status": "ok"}


def test_postgres_urls_get_psycopg_driver():
    assert _database_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert _database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert _database_url("sqlite:///x.db") == "sqlite:///x.db"


def test_schema_sql_matches_models():
    """db/schema.sql must name every table and column the app creates."""
    sql = (Path(__file__).parents[1] / "db" / "schema.sql").read_text()
    for table in Base.metadata.tables.values():
        assert f"CREATE TABLE {table.name}" in sql
        for column in table.columns:
            assert column.name in sql, f"{table.name}.{column.name} missing from schema.sql"


def test_sample_texts_pass_validation():
    """The 'Fill with sample texts' button must always produce a valid submission."""
    import json

    from app.schemas import SubmissionIn

    samples = json.loads((Path(__file__).parents[1] / "app" / "static" / "samples.json").read_text())
    SubmissionIn(texts=samples)
