"""Turns 10 texts into one analysis of at most 100 words."""
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import settings
from app.text import ANALYSIS_MAX_WORDS, count_words, limit_words

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_SECONDS = 20
ATTEMPTS = 2  # one retry on timeouts, rate limits and 5xx

PROMPT = (
    "You will receive 10 numbered texts. Write ONE combined analysis covering their "
    "shared themes, overall tone and key takeaways. Use a single plain-text paragraph, "
    "no lists or headings, and stay under 90 words."
)


class AnalysisError(Exception):
    """The AI service could not produce an analysis."""


@dataclass(frozen=True)
class Analysis:
    text: str
    word_count: int
    model: str


class Analyzer(Protocol):
    def __call__(self, texts: list[str]) -> Analysis: ...


def _finish(raw: str, model: str) -> Analysis:
    # The prompt asks for <90 words; this is the actual guarantee.
    text = limit_words(raw.strip(), ANALYSIS_MAX_WORDS)
    if not text:
        raise AnalysisError("The AI service returned an empty analysis")
    return Analysis(text=text, word_count=count_words(text), model=model)


def build_user_message(texts: list[str]) -> str:
    return "\n\n".join(f"Text {i}:\n{t.strip()}" for i, t in enumerate(texts, start=1))


class GroqAnalyzer:
    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None):
        self.api_key, self.model = api_key, model
        self.client = client or httpx.Client(timeout=TIMEOUT_SECONDS)

    def __call__(self, texts: list[str]) -> Analysis:
        if not self.api_key:
            raise AnalysisError("AI service is not configured (GROQ_API_KEY missing)")
        payload = {
            "model": self.model,
            "temperature": 0.4,
            # gpt-oss is a reasoning model: its hidden reasoning counts toward this
            # budget, so leave room for it. Length is enforced by limit_words anyway.
            "max_completion_tokens": 1500,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "messages": [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": build_user_message(texts)},
            ],
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        last_error = "unknown error"
        for _ in range(ATTEMPTS):
            try:
                response = self.client.post(GROQ_URL, json=payload, headers=headers)
            except httpx.HTTPError as exc:  # timeouts and connection errors
                last_error = type(exc).__name__
                continue
            if response.status_code == 429 or response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                continue
            if response.status_code != 200:
                raise AnalysisError(f"AI service rejected the request (HTTP {response.status_code})")
            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                raise AnalysisError("AI service returned an unexpected response")
            return _finish(content or "", self.model)
        raise AnalysisError(f"AI service unavailable ({last_error})")


def fake_analyzer(texts: list[str]) -> Analysis:
    """Deterministic stand-in for local dev and tests; never calls the network."""
    words = sum(count_words(t) for t in texts)
    return _finish(
        f"These {len(texts)} texts ({words} words in total) were analysed by the offline "
        "fake provider. Set LLM_PROVIDER=groq with a GROQ_API_KEY for a real analysis.",
        "fake",
    )


def get_analyzer() -> Analyzer:
    """FastAPI dependency; tests override it."""
    if settings.llm_provider == "fake":
        return fake_analyzer
    return GroqAnalyzer(settings.groq_api_key, settings.groq_model, client=_shared_client)


_shared_client = httpx.Client(timeout=TIMEOUT_SECONDS)
