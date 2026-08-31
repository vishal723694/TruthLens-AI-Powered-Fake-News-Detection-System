
import json
import pytest
from src.analytics import prediction_summary
from src.data_preprocessing import (
    clean_text,
    normalize_spaces,
    remove_emails,
    remove_html,
    remove_numbers,
    remove_punctuation,
    remove_urls,
)
from src.labels import LABELS, get_label
from src.services.history_service import HistoryService
from src.stats import average, maximum
from src.utils import (
    decode_label,
    is_valid_input,
    label_color,
    truncate_words,
)

@pytest.fixture
def p2p_history_file(tmp_path):
    file_path = tmp_path / "predictions.json"
    file_path.write_text("[]", encoding="utf-8")
    return file_path

def test_history_service_init_creates_file(p2p_history_file):
    target = p2p_history_file.parent / "new_history.json"
    if target.exists():
        target.unlink()
    service = HistoryService(history_file=target)
    assert target.exists()
    assert service.load() == []

def test_history_service_load_empty(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    assert service.load() == []

def test_history_service_load_corrupted_file(p2p_history_file):
    p2p_history_file.write_text("invalid json content", encoding="utf-8")
    service = HistoryService(history_file=p2p_history_file)
    assert service.load() == []

def test_history_service_save_single_record(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Breaking story text", "REAL", 0.92, "bert_v1")

    history = service.load()
    assert len(history) == 1
    assert history[0]["text"] == "Breaking story text"
    assert history[0]["prediction"] == "REAL"
    assert history[0]["confidence"] == 0.92

def test_history_service_save_multiple_records(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Story one", "REAL", 0.90, "m1")
    service.save("Story two", "FAKE", 0.80, "m2")

    history = service.load()
    assert len(history) == 2
    assert history[0]["text"] == "Story one"
    assert history[1]["text"] == "Story two"

def test_history_service_total_empty(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    assert service.total() == 0

def test_history_service_fake_count_positive(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "FAKE", 0.9, "m1")
    service.save("Item 2", "REAL", 0.8, "m1")
    service.save("Item 3", "FAKE", 0.7, "m1")
    assert service.fake_count() == 2

def test_history_service_real_count_positive(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "REAL", 0.95, "m1")
    service.save("Item 2", "REAL", 0.85, "m1")
    assert service.real_count() == 2

def test_history_service_fake_and_real_count_combination(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "REAL", 0.9, "m1")
    service.save("Item 2", "FAKE", 0.8, "m1")
    assert service.total() == service.fake_count() + service.real_count()

def test_history_service_average_confidence_empty(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    assert service.average_confidence() == 0

def test_history_service_average_confidence_single(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "REAL", 0.84, "m1")
    assert pytest.approx(service.average_confidence(), 0.001) == 0.84

def test_history_service_average_confidence_multiple(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "REAL", 0.90, "m1")
    service.save("Item 2", "FAKE", 0.80, "m1")
    assert pytest.approx(service.average_confidence(), 0.001) == 0.85

def test_history_service_latest_default_limit(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    for i in range(15):
        service.save(f"Story {i}", "REAL", 0.9, "m1")
    latest_items = service.latest()
    assert len(latest_items) == 10
    assert latest_items[-1]["text"] == "Story 14"

def test_history_service_latest_custom_limit(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    for i in range(5):
        service.save(f"Story {i}", "REAL", 0.9, "m1")
    latest_items = service.latest(limit=2)
    assert len(latest_items) == 2
    assert latest_items[0]["text"] == "Story 3"

def test_history_service_latest_limit_exceeds_total(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Story 1", "REAL", 0.9, "m1")
    latest_items = service.latest(limit=10)
    assert len(latest_items) == 1

def test_history_service_search_empty(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    assert service.search("keyword") == []

def test_history_service_search_found_single(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Global economic growth news", "REAL", 0.9, "m1")
    service.save("Local weather report", "REAL", 0.8, "m1")

    results = service.search("economic")
    assert len(results) == 1
    assert "economic" in results[0]["text"]

def test_history_service_search_found_multiple(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Market update inflation", "REAL", 0.9, "m1")
    service.save("Market report stocks", "REAL", 0.8, "m1")

    results = service.search("market")
    assert len(results) == 2

def test_history_service_search_case_insensitive(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("BREAKING NEWS TODAY", "REAL", 0.9, "m1")

    results = service.search("breaking")
    assert len(results) == 1

def test_history_service_search_not_found(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Headline story", "REAL", 0.9, "m1")

    assert service.search("nonexistent") == []

def test_history_service_clear_empty(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.clear()
    assert service.total() == 0

def test_history_service_clear_populated(p2p_history_file):
    service = HistoryService(history_file=p2p_history_file)
    service.save("Item 1", "REAL", 0.9, "m1")
    service.save("Item 2", "FAKE", 0.8, "m1")

    assert service.total() == 2
    service.clear()
    assert service.total() == 0

def test_decode_label_zero_fake():
    assert decode_label(0) == "FAKE"

def test_decode_label_one_real():
    assert decode_label(1) == "REAL"

def test_label_color_fake_red():
    assert label_color("FAKE") == "#ef4444"

def test_label_color_real_green():
    assert label_color("REAL") == "#22c55e"

def test_label_color_other():
    assert label_color("OTHER") == "#22c55e"

def test_truncate_words_under_limit():
    text = "alpha bravo charlie"
    assert truncate_words(text, max_words=5) == "alpha bravo charlie"

def test_truncate_words_at_limit():
    text = "one two three four"
    assert truncate_words(text, max_words=4) == "one two three four"

def test_truncate_words_over_limit():
    text = "one two three four five six"
    assert truncate_words(text, max_words=3) == "one two three"

def test_truncate_words_custom_max():
    text = "word1 word2 word3 word4 word5"
    assert truncate_words(text, max_words=2) == "word1 word2"

def test_is_valid_input_empty_str():
    valid, msg = is_valid_input("")
    assert not valid
    assert "empty" in msg.lower()

def test_is_valid_input_whitespace_only():
    valid, msg = is_valid_input("   \n\t  ")
    assert not valid
    assert "empty" in msg.lower()

def test_is_valid_input_too_few_words():
    valid, msg = is_valid_input("one two")
    assert not valid
    assert "three words" in msg.lower()

def test_is_valid_input_valid_three_words():
    valid, msg = is_valid_input("one two three")
    assert valid
    assert msg is None

def test_is_valid_input_valid_many_words():
    valid, msg = is_valid_input("This is a complete news story headline")
    assert valid
    assert msg is None

def test_remove_urls_http():
    text = "Visit http://example.com for details"
    assert remove_urls(text).strip() == "Visit  for details"

def test_remove_urls_https():
    text = "Check https://secure.org/page now"
    assert remove_urls(text).strip() == "Check  now"

def test_remove_urls_no_urls():
    text = "Plain text without links"
    assert remove_urls(text) == text

def test_remove_html_simple_tags():
    text = "<p>Hello <b>World</b></p>"
    assert remove_html(text) == "Hello World"

def test_remove_html_nested_tags():
    text = "<div><span>Text</span></div>"
    assert remove_html(text) == "Text"

def test_remove_emails_standard():
    text = "Contact user@example.com for info"
    assert remove_emails(text).strip() == "Contact  for info"

def test_remove_emails_no_emails():
    text = "No email addresses here"
    assert remove_emails(text) == text

def test_remove_numbers_digits():
    text = "Report 123 from year 2026"
    assert remove_numbers(text).strip() == "Report  from year"

def test_remove_punctuation_standard():
    text = "Hello, world! How's it going?"
    assert remove_punctuation(text) == "Hello world Hows it going"

def test_normalize_spaces_multiple_spaces():
    text = "Word1   word2    word3"
    assert normalize_spaces(text) == "Word1 word2 word3"

def test_normalize_spaces_tabs_newlines():
    text = "Line1\nLine2\tLine3"
    assert normalize_spaces(text) == "Line1 Line2 Line3"

def test_clean_text_empty():
    assert clean_text("") == ""

def test_clean_text_combined_preprocessing():
    text = "<b>Check</b> https://example.com 123 items!"
    cleaned = clean_text(text)
    assert "check" in cleaned
    assert "123" not in cleaned
    assert "example" not in cleaned

def test_clean_text_lowercase_conversion():
    text = "UPPERCASE WORDS"
    assert clean_text(text) == "uppercase words"

# ---------------------------------------------------------------------------
# src.analytics.prediction_summary - pre-existing helper the dashboard reuses
# ---------------------------------------------------------------------------

def test_prediction_summary_basic_shape():
    result = prediction_summary(2, 3)
    assert result == {"total": 5, "fake": 2, "real": 3}


def test_prediction_summary_keys_exact_and_total_is_sum():
    result = prediction_summary(7, 11)
    assert set(result.keys()) == {"total", "fake", "real"}
    assert result["total"] == result["fake"] + result["real"]


def test_prediction_summary_all_zero():
    assert prediction_summary(0, 0) == {"total": 0, "fake": 0, "real": 0}


# ---------------------------------------------------------------------------
# src.stats.average / src.stats.maximum - pre-existing helpers the dashboard reuses
# ---------------------------------------------------------------------------

def test_average_empty_returns_zero():
    assert average([]) == 0


def test_average_multiple_values():
    assert average([0.2, 0.4, 0.6]) == pytest.approx(0.4)


def test_maximum_empty_returns_zero():
    assert maximum([]) == 0


def test_maximum_multiple_values():
    assert maximum([0.1, 0.9, 0.5]) == 0.9


# ---------------------------------------------------------------------------
# src.labels - pre-existing label lookup table
# ---------------------------------------------------------------------------

def test_labels_table_contents():
    assert LABELS == {0: "FAKE", 1: "REAL"}


def test_get_label_known_and_unknown():
    assert get_label(0) == "FAKE"
    assert get_label(1) == "REAL"
    assert get_label(99) == "UNKNOWN"



def test_is_valid_input_return_value_length():
    assert len(is_valid_input("one two three")) == 3
