"""Tables. db/schema.sql is the same schema written as plain SQL."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    items: Mapped[list["SubmissionItem"]] = relationship(
        order_by="SubmissionItem.position", cascade="all, delete-orphan"
    )
    analysis: Mapped["Analysis"] = relationship(cascade="all, delete-orphan")


class SubmissionItem(Base):
    __tablename__ = "submission_items"
    __table_args__ = (
        UniqueConstraint("submission_id", "position"),
        CheckConstraint("position BETWEEN 1 AND 10", name="position_range"),
        CheckConstraint("word_count > 0", name="word_count_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"))
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int]


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (CheckConstraint("word_count BETWEEN 1 AND 100", name="analysis_word_limit"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), unique=True
    )
    analysis_text: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int]
    model_used: Mapped[str] = mapped_column(String(100))
    # sha256 of the 10 texts: identical submissions reuse an analysis instead of a new AI call.
    input_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    from_cache: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class RateEvent(Base):
    """One row per signup or failed login, counted by app/limits.py."""

    __tablename__ = "rate_events"
    __table_args__ = (Index("ix_rate_events_lookup", "bucket", "key", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(20))
    key: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
