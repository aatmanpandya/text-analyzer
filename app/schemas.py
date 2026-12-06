"""Request and response bodies (these also drive the Swagger docs)."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.text import MAX_WORDS, MIN_WORDS, count_words

TEXT_COUNT = 10

# SQLite drops timezone info; every stored time is UTC, so mark it as such.
UtcDatetime = Annotated[datetime, AfterValidator(lambda d: d if d.tzinfo else d.replace(tzinfo=timezone.utc))]


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)

    @field_validator("email")
    @classmethod
    def lowercase(cls, v: str) -> str:
        return v.lower()

    @field_validator("password")
    @classmethod
    def fits_bcrypt(cls, v: str) -> str:
        # bcrypt ignores everything past 72 bytes, and emoji take 4 bytes each.
        if len(v.encode()) > 72:
            raise ValueError("password is too long (max 72 bytes)")
        if "\x00" in v:
            raise ValueError("password contains invalid characters")
        return v


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    created_at: UtcDatetime


class AuthResponse(BaseModel):
    user: UserOut
    access_token: str = Field(description="Also set as an httpOnly cookie; use as a Bearer token in Swagger.")
    token_type: str = "bearer"


class SubmissionIn(BaseModel):
    texts: list[str] = Field(
        min_length=TEXT_COUNT,
        max_length=TEXT_COUNT,
        description=f"Exactly {TEXT_COUNT} texts, each {MIN_WORDS}-{MAX_WORDS} words.",
    )

    @field_validator("texts")
    @classmethod
    def each_text_in_range(cls, texts: list[str]) -> list[str]:
        problems = []
        for i, text in enumerate(texts, start=1):
            if len(text) > 5000:
                problems.append(f"text {i} is longer than 5000 characters")
                continue
            if "\x00" in text:  # Postgres TEXT cannot store NUL bytes
                problems.append(f"text {i} contains invalid characters")
                continue
            n = count_words(text)
            if not MIN_WORDS <= n <= MAX_WORDS:
                problems.append(f"text {i} has {n} words")
        if problems:
            raise ValueError(f"each text needs {MIN_WORDS}-{MAX_WORDS} words: " + "; ".join(problems))
        return [t.strip() for t in texts]


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    position: int
    content: str
    word_count: int


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    analysis_text: str
    word_count: int
    model_used: str
    from_cache: bool = Field(description="True when an identical earlier submission's analysis was reused (no AI call).")
    created_at: UtcDatetime


class SubmissionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: UtcDatetime
    analysis: AnalysisOut


class SubmissionOut(SubmissionSummary):
    items: list[ItemOut]


class SubmissionPage(BaseModel):
    items: list[SubmissionSummary]
    total: int
    limit: int
    offset: int


class ErrorOut(BaseModel):
    detail: str
