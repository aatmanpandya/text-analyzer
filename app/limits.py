"""Abuse limits, all in one place. Counters live in the database, so they hold
across server instances (Vercel runs several) without Redis.

| Limit                         | Default        | Stops                                   |
|-------------------------------|----------------|-----------------------------------------|
| submissions per user          | 10 / hour      | one account hammering the AI            |
| AI calls, all users           | 300 / day      | many accounts draining the Groq key     |
| signups per IP                | 5 / hour       | farming accounts to dodge the user limit|
| failed logins per IP / email  | 10 / 15 min    | password guessing                       |
"""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Analysis, RateEvent, Submission, User

SIGNUPS_PER_IP_PER_HOUR = 5
LOGIN_FAILURES_PER_15_MIN = 10


def _since(**delta) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**delta)


def _reject(message: str, code: int = status.HTTP_429_TOO_MANY_REQUESTS) -> HTTPException:
    return HTTPException(code, message, headers={"Retry-After": "3600"})


def client_ip(request: Request) -> str:
    # Vercel sets X-Forwarded-For itself and overwrites what the client sent.
    # Behind a proxy that does not, this header can be spoofed.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def _count(db: Session, bucket: str, key: str, since: datetime) -> int:
    return db.scalar(
        select(func.count()).where(RateEvent.bucket == bucket, RateEvent.key == key, RateEvent.created_at >= since)
    )


def record(db: Session, bucket: str, key: str) -> None:
    """Log one event; also drops this key's events older than a day. Caller commits."""
    db.execute(delete(RateEvent).where(RateEvent.bucket == bucket, RateEvent.key == key, RateEvent.created_at < _since(days=1)))
    db.add(RateEvent(bucket=bucket, key=key))


def check_signup(db: Session, ip: str) -> None:
    if _count(db, "signup", ip, _since(hours=1)) >= SIGNUPS_PER_IP_PER_HOUR:
        raise _reject("Too many accounts created from this network. Try again in an hour.")


def check_login(db: Session, ip: str, email: str) -> None:
    since = _since(minutes=15)
    if (
        _count(db, "login_fail_ip", ip, since) >= LOGIN_FAILURES_PER_15_MIN
        or _count(db, "login_fail_email", email, since) >= LOGIN_FAILURES_PER_15_MIN
    ):
        raise _reject("Too many failed logins. Try again in 15 minutes.")


def record_login_failure(db: Session, ip: str, email: str) -> None:
    record(db, "login_fail_ip", ip)
    record(db, "login_fail_email", email)
    db.commit()


def check_user_submissions(db: Session, user: User) -> None:
    recent = db.scalar(
        select(func.count()).where(Submission.user_id == user.id, Submission.created_at >= _since(hours=1))
    )
    if recent >= settings.submissions_per_hour:
        raise _reject(f"Limit is {settings.submissions_per_hour} submissions per hour. Try again later.")


def check_daily_ai_budget(db: Session) -> None:
    """Cap on real AI calls across all users; cached analyses do not count."""
    calls = db.scalar(
        select(func.count()).where(Analysis.from_cache.is_(False), Analysis.created_at >= _since(days=1))
    )
    if calls >= settings.ai_calls_per_day:
        raise _reject("The service has reached its daily analysis limit. Try again tomorrow.", status.HTTP_503_SERVICE_UNAVAILABLE)
