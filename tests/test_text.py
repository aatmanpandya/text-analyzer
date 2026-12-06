from app.text import count_words, limit_words


def test_count_words_handles_any_whitespace():
    assert count_words("  one two\nthree\tfour  ") == 4
    assert count_words("") == 0
    assert count_words("   \n ") == 0


def test_limit_words_leaves_short_text_alone():
    assert limit_words("Short and sweet.", 100) == "Short and sweet."


def test_limit_words_never_exceeds_limit():
    text = " ".join(f"w{i}" for i in range(500))
    out = limit_words(text, 100)
    assert count_words(out) <= 100


def test_limit_words_backs_up_to_sentence_end():
    first = " ".join(["alpha"] * 80) + "."
    text = first + " " + " ".join(["beta"] * 50) + "."
    assert limit_words(text, 100) == first


def test_limit_words_hard_cuts_when_no_late_sentence_end():
    text = "Hi. " + " ".join(["gamma"] * 200)
    out = limit_words(text, 100)
    assert count_words(out) == 100
    assert out.endswith("…")


def test_limit_words_exactly_at_limit_is_unchanged():
    text = " ".join(["x"] * 100)
    assert limit_words(text, 100) == text
