"""Word counting and the 100-word cap. The frontend counts words the same way."""

MIN_WORDS, MAX_WORDS = 150, 250
ANALYSIS_MAX_WORDS = 100


def count_words(text: str) -> int:
    return len(text.split())


def limit_words(text: str, max_words: int = ANALYSIS_MAX_WORDS) -> str:
    """Return text cut to at most max_words, ending on a whole sentence where possible."""
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    cut = " ".join(words[:max_words])
    last_stop = max(cut.rfind(mark) for mark in ".!?")
    # Only back up to a sentence end if that keeps most of the text.
    if last_stop >= len(cut) // 2:
        return cut[: last_stop + 1]
    return cut.rstrip(",;:") + "…"
