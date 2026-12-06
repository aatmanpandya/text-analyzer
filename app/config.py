"""Settings read once from environment variables. Nothing secret lives in code."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _database_url(raw: str) -> str:
    # Neon and Supabase hand out "postgres://" or "postgresql://" URLs; SQLAlchemy
    # needs the driver named explicitly to use psycopg 3.
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix):]
    return raw


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret: str
    llm_provider: str
    groq_api_key: str
    groq_model: str
    cookie_secure: bool
    submissions_per_hour: int
    ai_calls_per_day: int
    token_hours: int = 24


def load_settings() -> Settings:
    jwt_secret = os.getenv("JWT_SECRET", "")
    if not jwt_secret:
        raise RuntimeError("JWT_SECRET must be set (see .env.example)")
    return Settings(
        database_url=_database_url(os.getenv("DATABASE_URL") or "sqlite:///./dev.db"),
        jwt_secret=jwt_secret,
        llm_provider=os.getenv("LLM_PROVIDER", "groq"),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        submissions_per_hour=int(os.getenv("SUBMISSIONS_PER_HOUR", "10")),
        ai_calls_per_day=int(os.getenv("AI_CALLS_PER_DAY", "300")),
    )


settings = load_settings()
