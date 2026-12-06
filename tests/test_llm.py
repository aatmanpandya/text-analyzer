import httpx
import pytest

from app.llm import AnalysisError, GroqAnalyzer, build_user_message
from app.text import count_words

TEXTS = ["first text", "second text"]


def groq(handler) -> GroqAnalyzer:
    return GroqAnalyzer("key", "test-model", client=httpx.Client(transport=httpx.MockTransport(handler)))


def ok(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_returns_analysis_and_model():
    result = groq(lambda req: ok("A calm, hopeful set of texts."))(TEXTS)
    assert result.text == "A calm, hopeful set of texts."
    assert result.word_count == 6
    assert result.model == "test-model"


def test_sends_key_and_numbered_texts():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["Authorization"]
        seen["body"] = req.read().decode()
        return ok("Fine.")

    groq(handler)(TEXTS)
    assert seen["auth"] == "Bearer key"
    assert "Text 1:" in seen["body"] and "Text 2:" in seen["body"]


def test_long_model_output_is_capped_at_100_words():
    result = groq(lambda req: ok(" ".join(["verbose"] * 300)))(TEXTS)
    assert result.word_count == 100
    assert count_words(result.text) == 100


def test_retries_once_on_server_error_then_succeeds():
    responses = iter([httpx.Response(503), ok("Recovered.")])
    assert groq(lambda req: next(responses))(TEXTS).text == "Recovered."


def test_retries_once_on_timeout_then_fails():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(AnalysisError, match="ReadTimeout"):
        groq(handler)(TEXTS)
    assert len(calls) == 2


def test_client_error_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(401)

    with pytest.raises(AnalysisError, match="401"):
        groq(handler)(TEXTS)
    assert len(calls) == 1


@pytest.mark.parametrize("body", [{}, {"choices": []}, {"choices": [{"message": {}}]}])
def test_malformed_response_raises(body):
    with pytest.raises(AnalysisError):
        groq(lambda req: httpx.Response(200, json=body))(TEXTS)


def test_empty_content_raises():
    with pytest.raises(AnalysisError, match="empty"):
        groq(lambda req: ok("   "))(TEXTS)


def test_missing_key_raises():
    with pytest.raises(AnalysisError, match="GROQ_API_KEY"):
        GroqAnalyzer("", "m")(TEXTS)


def test_user_message_numbers_texts():
    assert build_user_message(["a", "b"]) == "Text 1:\na\n\nText 2:\nb"
