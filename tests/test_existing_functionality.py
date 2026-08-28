"""Regression coverage: the existing history writers keep working
unchanged when history I/O moves behind the shared store.  Every test
passes both before and after the change and touches only the public
surface of ``src.utils`` and ``HistoryService``.
"""

import csv
import json
from datetime import datetime, timedelta

import pytest

from src.utils import (
    HISTORY_FILE,
    clear_history,
    load_history,
    save_prediction,
)
from src.services.history_service import HistoryService


@pytest.fixture(autouse=True)
def _clean_shared_history_file():
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    yield
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    for leftover in HISTORY_FILE.parent.glob("*.tmp"):
        leftover.unlink()


def _seed(records, path=None):
    path = path or HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records), encoding="utf-8")


def _load(path=None):
    path = path or HISTORY_FILE
    return json.loads(path.read_text(encoding="utf-8"))


def _dated_records(count, *, base_age_days=10, key="text_preview"):
    now = datetime.now()
    out = []
    for i in range(count):
        ts = now - timedelta(days=base_age_days) + timedelta(seconds=i)
        out.append({
            "timestamp": ts.isoformat(),
            key: f"seed-{i}",
            "model": "seed",
            "prediction": "REAL" if i % 2 else "FAKE",
            "confidence": 0.5,
            "top_words": [],
            "human_explanation": "",
        })
    return out


# === src.utils.save_prediction  /  load_history  /  clear_history ===

def test_save_prediction_creates_history_file():
    save_prediction("a perfectly ordinary news article", "basic", "REAL", 0.9)
    assert HISTORY_FILE.exists()


def test_save_prediction_appends_one_record():
    save_prediction("a perfectly ordinary news article", "basic", "REAL", 0.9)
    assert len(load_history()) == 1


def test_save_prediction_accumulates_records():
    save_prediction("first article body text here", "basic", "REAL", 0.9)
    save_prediction("second article body text here", "basic", "FAKE", 0.2)
    save_prediction("third article body text here", "basic", "REAL", 0.6)
    assert len(load_history()) == 3


def test_save_prediction_record_has_timestamp_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "timestamp" in load_history()[0]


def test_save_prediction_record_has_text_preview_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "text_preview" in load_history()[0]


def test_save_prediction_record_has_model_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "model" in load_history()[0]


def test_save_prediction_record_has_prediction_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "prediction" in load_history()[0]


def test_save_prediction_record_has_confidence_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "confidence" in load_history()[0]


def test_save_prediction_record_has_top_words_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "top_words" in load_history()[0]


def test_save_prediction_record_has_human_explanation_key():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert "human_explanation" in load_history()[0]


def test_save_prediction_record_has_exactly_seven_keys():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert len(load_history()[0]) == 7


def test_save_prediction_timestamp_is_iso_parseable():
    save_prediction("news article body", "basic", "REAL", 0.9)
    ts = load_history()[0]["timestamp"]
    assert isinstance(datetime.fromisoformat(ts), datetime)


def test_save_prediction_truncates_preview_to_200_chars():
    long_text = "word " * 200
    save_prediction(long_text, "basic", "REAL", 0.9)
    assert load_history()[0]["text_preview"] == long_text[:200]


def test_save_prediction_short_text_preview_is_unchanged():
    save_prediction("short article", "basic", "REAL", 0.9)
    assert load_history()[0]["text_preview"] == "short article"


def test_save_prediction_rounds_confidence_to_four_decimals():
    save_prediction("news article body", "basic", "REAL", 0.123456789)
    assert load_history()[0]["confidence"] == 0.1235


def test_save_prediction_confidence_is_float():
    save_prediction("news article body", "basic", "REAL", 1)
    assert isinstance(load_history()[0]["confidence"], float)


def test_save_prediction_default_top_words_is_empty_list():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert load_history()[0]["top_words"] == []


def test_save_prediction_keeps_supplied_top_words():
    save_prediction("news article body", "basic", "REAL", 0.9,
                    top_words=["alpha", "beta"])
    assert load_history()[0]["top_words"] == ["alpha", "beta"]


def test_save_prediction_default_human_explanation_is_empty_string():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert load_history()[0]["human_explanation"] == ""


def test_save_prediction_keeps_supplied_human_explanation():
    save_prediction("news article body", "basic", "REAL", 0.9,
                    human_explanation="looks legit")
    assert load_history()[0]["human_explanation"] == "looks legit"


def test_save_prediction_stores_model_verbatim():
    save_prediction("news article body", "Basic Model (TF-IDF + LR)", "REAL", 0.9)
    assert load_history()[0]["model"] == "Basic Model (TF-IDF + LR)"


def test_save_prediction_stores_prediction_verbatim():
    save_prediction("news article body", "basic", "FAKE", 0.9)
    assert load_history()[0]["prediction"] == "FAKE"


def test_save_prediction_preserves_insertion_order():
    save_prediction("aaa article body text", "basic", "REAL", 0.9)
    save_prediction("bbb article body text", "basic", "REAL", 0.9)
    save_prediction("ccc article body text", "basic", "REAL", 0.9)
    previews = [r["text_preview"] for r in load_history()]
    assert previews == ["aaa article body text", "bbb article body text",
                        "ccc article body text"]


def test_load_history_returns_list():
    save_prediction("news article body", "basic", "REAL", 0.9)
    assert isinstance(load_history(), list)


def test_load_history_empty_when_file_missing():
    assert load_history() == []


def test_load_history_empty_when_file_is_corrupt():
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text("{ this is not valid json", encoding="utf-8")
    assert load_history() == []


def test_load_history_reads_back_saved_content():
    save_prediction("round trip article body", "basic", "FAKE", 0.44)
    record = load_history()[0]
    assert record["prediction"] == "FAKE"
    assert record["confidence"] == 0.44


def test_clear_history_results_in_empty_history():
    save_prediction("news article body", "basic", "REAL", 0.9)
    clear_history()
    assert load_history() == []


def test_clear_history_leaves_readable_file():
    save_prediction("news article body", "basic", "REAL", 0.9)
    clear_history()
    assert isinstance(load_history(), list)


def test_save_after_clear_starts_fresh():
    save_prediction("news article body one", "basic", "REAL", 0.9)
    clear_history()
    save_prediction("news article body two", "basic", "FAKE", 0.1)
    history = load_history()
    assert len(history) == 1
    assert history[0]["prediction"] == "FAKE"


# === HistoryService ===

@pytest.fixture
def service(tmp_path):
    return HistoryService(str(tmp_path / "predictions.json"))


def test_history_service_creates_file_on_init(tmp_path):
    path = tmp_path / "predictions.json"
    HistoryService(str(path))
    assert path.exists()


def test_history_service_init_file_is_empty_list(tmp_path):
    path = tmp_path / "predictions.json"
    svc = HistoryService(str(path))
    assert svc.load() == []


def test_history_service_init_does_not_clobber_existing(tmp_path):
    path = tmp_path / "predictions.json"
    seed = [{"timestamp": datetime.now().isoformat(), "text": "kept",
             "prediction": "REAL", "confidence": 0.5, "model": "m",
             "explanation": "", "top_words": []}]
    path.write_text(json.dumps(seed), encoding="utf-8")
    svc = HistoryService(str(path))
    assert len(svc.load()) == 1


def test_history_service_save_appends_record(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert len(service.load()) == 1


def test_history_service_save_accumulates(service):
    service.save("article one", "REAL", 0.8, "basic")
    service.save("article two", "FAKE", 0.2, "basic")
    assert len(service.load()) == 2


def test_history_service_record_has_timestamp_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "timestamp" in service.load()[0]


def test_history_service_record_has_text_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "text" in service.load()[0]


def test_history_service_record_has_prediction_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "prediction" in service.load()[0]


def test_history_service_record_has_confidence_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "confidence" in service.load()[0]


def test_history_service_record_has_model_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "model" in service.load()[0]


def test_history_service_record_has_explanation_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "explanation" in service.load()[0]


def test_history_service_record_has_top_words_key(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert "top_words" in service.load()[0]


def test_history_service_record_has_exactly_seven_keys(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert len(service.load()[0]) == 7


def test_history_service_stores_confidence_unrounded(service):
    service.save("an article", "REAL", 0.123456789, "basic")
    assert service.load()[0]["confidence"] == 0.123456789


def test_history_service_does_not_truncate_text(service):
    long_text = "x" * 500
    service.save(long_text, "REAL", 0.8, "basic")
    assert service.load()[0]["text"] == long_text


def test_history_service_default_explanation_is_empty(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert service.load()[0]["explanation"] == ""


def test_history_service_keeps_supplied_explanation(service):
    service.save("an article", "REAL", 0.8, "basic", explanation="because")
    assert service.load()[0]["explanation"] == "because"


def test_history_service_default_top_words_is_empty_list(service):
    service.save("an article", "REAL", 0.8, "basic")
    assert service.load()[0]["top_words"] == []


def test_history_service_keeps_supplied_top_words(service):
    service.save("an article", "REAL", 0.8, "basic", top_words=["p", "q"])
    assert service.load()[0]["top_words"] == ["p", "q"]


def test_history_service_timestamp_is_iso_parseable(service):
    service.save("an article", "REAL", 0.8, "basic")
    ts = service.load()[0]["timestamp"]
    assert isinstance(datetime.fromisoformat(ts), datetime)


def test_history_service_load_returns_list(service):
    assert isinstance(service.load(), list)


def test_history_service_load_empty_when_corrupt(tmp_path):
    path = tmp_path / "predictions.json"
    path.write_text("nonsense{", encoding="utf-8")
    svc = HistoryService(str(path))
    assert svc.load() == []


def test_history_service_clear_empties_history(service):
    service.save("an article", "REAL", 0.8, "basic")
    service.clear()
    assert service.load() == []


def test_history_service_total_counts_records(service):
    service.save("a", "REAL", 0.8, "m")
    service.save("b", "FAKE", 0.8, "m")
    service.save("c", "REAL", 0.8, "m")
    assert service.total() == 3


def test_history_service_total_zero_when_empty(service):
    assert service.total() == 0


def test_history_service_fake_count(service):
    service.save("a", "FAKE", 0.8, "m")
    service.save("b", "FAKE", 0.8, "m")
    service.save("c", "REAL", 0.8, "m")
    assert service.fake_count() == 2


def test_history_service_real_count(service):
    service.save("a", "FAKE", 0.8, "m")
    service.save("b", "REAL", 0.8, "m")
    service.save("c", "REAL", 0.8, "m")
    assert service.real_count() == 2


def test_history_service_average_confidence(service):
    service.save("a", "REAL", 0.2, "m")
    service.save("b", "REAL", 0.4, "m")
    service.save("c", "REAL", 0.6, "m")
    assert service.average_confidence() == pytest.approx(0.4)


def test_history_service_average_confidence_zero_when_empty(service):
    assert service.average_confidence() == 0


def test_history_service_latest_returns_tail(service):
    for i in range(5):
        service.save(f"article {i}", "REAL", 0.5, "m")
    latest = service.latest(2)
    assert len(latest) == 2
    assert latest[-1]["text"] == "article 4"


def test_history_service_latest_default_limit_is_ten(service):
    for i in range(15):
        service.save(f"article {i}", "REAL", 0.5, "m")
    assert len(service.latest()) == 10


def test_history_service_search_is_case_insensitive(service):
    service.save("Breaking News about Elections", "REAL", 0.5, "m")
    service.save("sports roundup", "REAL", 0.5, "m")
    results = service.search("elections")
    assert len(results) == 1
    assert results[0]["text"] == "Breaking News about Elections"


def test_history_service_search_no_match_returns_empty(service):
    service.save("some article text", "REAL", 0.5, "m")
    assert service.search("absent") == []


def test_history_service_export_csv_writes_rows(service, tmp_path):
    service.save("article one", "REAL", 0.5, "m")
    service.save("article two", "FAKE", 0.7, "m")
    out = tmp_path / "export.csv"
    service.export_csv(str(out))
    with open(out, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert rows[0]["prediction"] == "REAL"


def test_history_service_export_csv_has_header(service, tmp_path):
    service.save("article one", "REAL", 0.5, "m")
    out = tmp_path / "export.csv"
    service.export_csv(str(out))
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert "prediction" in header
    assert "confidence" in header


def test_history_service_export_csv_empty_history_writes_nothing(service, tmp_path):
    out = tmp_path / "export.csv"
    result = service.export_csv(str(out))
    assert result is None
    assert not out.exists()


def test_history_service_multiple_instances_share_file(tmp_path):
    path = str(tmp_path / "predictions.json")
    HistoryService(path).save("shared article", "REAL", 0.5, "m")
    assert HistoryService(path).total() == 1


def test_history_service_load_reflects_saved_prediction_value(service):
    service.save("an article", "FAKE", 0.9, "basic")
    assert service.load()[0]["prediction"] == "FAKE"


def test_history_service_preserves_insertion_order(service):
    service.save("first", "REAL", 0.5, "m")
    service.save("second", "REAL", 0.5, "m")
    service.save("third", "REAL", 0.5, "m")
    assert [r["text"] for r in service.load()] == ["first", "second", "third"]


# === writing a normal-sized history stays lossless (nothing dropped,
#     reordered or mangled while within the limits) ===

def test_save_prediction_small_history_keeps_every_record():
    _seed(_dated_records(10))
    save_prediction("another short article body", "m", "REAL", 0.9)
    assert len(_load()) == 11


def test_save_prediction_history_of_five_hundred_after_write_is_intact():
    _seed(_dated_records(499))
    save_prediction("fills the last remaining slot", "m", "REAL", 0.6)
    assert len(_load()) == 500


def test_save_prediction_keeps_recent_record_seeded_directly():
    _seed([{
        "timestamp": (datetime.now() - timedelta(days=3)).isoformat(),
        "text_preview": "recent-seed", "model": "m", "prediction": "REAL",
        "confidence": 0.5, "top_words": [], "human_explanation": "",
    }])
    save_prediction("a current article body text", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "recent-seed" in previews


def test_save_prediction_keeps_record_without_timestamp_field():
    _seed([{"text_preview": "no-timestamp", "model": "m", "prediction": "REAL",
            "confidence": 0.5, "top_words": [], "human_explanation": ""}])
    save_prediction("a current article body text", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "no-timestamp" in previews


def test_save_prediction_keeps_record_with_odd_timestamp_string():
    _seed([{"timestamp": "sometime yesterday", "text_preview": "odd-ts",
            "model": "m", "prediction": "REAL", "confidence": 0.5,
            "top_words": [], "human_explanation": ""}])
    save_prediction("a current article body text", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "odd-ts" in previews


def test_save_prediction_never_leaves_temp_files_behind():
    for i in range(15):
        save_prediction(f"article number {i} body text", "m", "REAL", 0.5)
    assert list(HISTORY_FILE.parent.glob("*.tmp")) == []


def test_save_prediction_file_is_always_a_json_array():
    _seed(_dated_records(120))
    save_prediction("array shape check article", "m", "REAL", 0.8)
    parsed = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    assert isinstance(parsed, list)


def test_save_prediction_newest_record_keeps_full_payload():
    _seed(_dated_records(50))
    save_prediction("payload article body text", "basic-model", "REAL", 0.4242,
                    top_words=["a", "b"], human_explanation="note")
    newest = _load()[-1]
    assert newest["model"] == "basic-model"
    assert newest["top_words"] == ["a", "b"]
    assert newest["human_explanation"] == "note"
    assert newest["confidence"] == 0.4242


def test_history_service_small_history_keeps_every_record(tmp_path):
    path = tmp_path / "svc.json"
    _seed(_dated_records(4, key="text"), path=path)
    svc = HistoryService(str(path))
    svc.save("fifth entry", "FAKE", 0.4, "m")
    assert len(_load(path)) == 5
