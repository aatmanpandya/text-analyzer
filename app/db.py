from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# Neon's pooled endpoint (PgBouncer) and serverless restarts don't mix with
# server-side prepared statements, so psycopg is told not to create them.
_connect_args = {"prepare_threshold": None} if settings.database_url.startswith("postgresql+psycopg") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db
