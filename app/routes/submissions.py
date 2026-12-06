from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import get_db
from app.llm import AnalysisError, Analyzer, get_analyzer
from app.models import Analysis, Submission, SubmissionItem, User
from app.schemas import ErrorOut, SubmissionIn, SubmissionOut, SubmissionPage
from app.security import current_user
from app.text import count_words

router = APIRouter(prefix="/submissions", tags=["submissions"])
MAX_INT = 2**31 - 1  # Postgres INTEGER; larger values would crash the query
NOT_LOGGED_IN = {401: {"model": ErrorOut, "description": "Not logged in"}}


def _check_rate_limit(db: Session, user: User) -> None:
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = db.scalar(
        select(func.count()).where(Submission.user_id == user.id, Submission.created_at >= since)
    )
    if recent >= settings.submissions_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Limit is {settings.submissions_per_hour} submissions per hour. Try again later.",
        )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SubmissionOut,
    responses={
        **NOT_LOGGED_IN,
        429: {"model": ErrorOut, "description": "Too many submissions this hour"},
        502: {"model": ErrorOut, "description": "AI service failed; nothing was saved"},
    },
)
def create_submission(
    body: SubmissionIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    analyze: Analyzer = Depends(get_analyzer),
):
    """Submit exactly 10 texts (150-250 words each) and get one analysis of at most 100 words."""
    _check_rate_limit(db, user)
    try:
        result = analyze(body.texts)
    except AnalysisError as exc:
        # Nothing is written when the AI call fails, so there are no half-saved submissions.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))

    submission = Submission(
        user_id=user.id,
        items=[
            SubmissionItem(position=i, content=t, word_count=count_words(t))
            for i, t in enumerate(body.texts, start=1)
        ],
        analysis=Analysis(analysis_text=result.text, word_count=result.word_count, model_used=result.model),
    )
    db.add(submission)
    db.commit()
    return submission


@router.get("", response_model=SubmissionPage, responses=NOT_LOGGED_IN)
def list_submissions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=MAX_INT),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """The logged-in user's submissions with their analyses, newest first."""
    mine = Submission.user_id == user.id
    total = db.scalar(select(func.count()).where(mine))
    rows = db.scalars(
        select(Submission)
        .where(mine)
        .options(selectinload(Submission.analysis))
        .order_by(Submission.created_at.desc(), Submission.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return SubmissionPage(items=rows, total=total, limit=limit, offset=offset)


@router.get(
    "/{submission_id}",
    response_model=SubmissionOut,
    responses={**NOT_LOGGED_IN, 404: {"model": ErrorOut, "description": "No such submission for this user"}},
)
def get_submission(
    submission_id: int = Path(ge=1, le=MAX_INT),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """One submission with its 10 texts and analysis. Other users' submissions return 404."""
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id, Submission.user_id == user.id)
        .options(selectinload(Submission.items), selectinload(Submission.analysis))
    )
    if submission is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found")
    return submission
