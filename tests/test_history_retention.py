"""End-to-end retention through the real history writers.  Each test
seeds ``predictions.json``, calls one production writer exactly once, and
asserts on the resulting file - the prior-state-dependent shape: read the
full history, add one record, trim to the limits, all on that one write.
"""

import json
import os
from datetime import datetime, timedelta

import pytest

from src import utils
from src.services.history_service import HistoryService


HISTORY_FILE = utils.HISTORY_FILE


@pytest.fixture(autouse=True)
def _clean_history_file():
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    yield
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    for leftover in HISTORY_FILE.parent.glob("*.tmp"):
        leftover.unlink()


@pytest.fixture(autouse=True)
def _clean_retention_env():
    names = ("MAX_HISTORY_RECORDS", "MAX_HISTORY_AGE_DAYS")
    saved = {n: os.environ.get(n) for n in names}
    for n in names:
        os.environ.pop(n, None)
    yield
    for n, v in saved.items():
        if v is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = v


def _seed(records, path=None):
    path = path or HISTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records), encoding="utf-8")


def _dated_records(count, *, base_age_days=10, key="text_preview"):
    """``count`` records, oldest first, each a second apart, all recent."""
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


def _shuffled(records):
    """A deterministic non-sorted permutation of ``records``."""
    order = list(range(len(records)))
    order = order[len(order) // 2:] + order[: len(order) // 2]
    order[0], order[-1] = order[-1], order[0]
    return [records[i] for i in order]


def _load(path=None):
    path = path or HISTORY_FILE
    return json.loads(path.read_text(encoding="utf-8"))


def _record_aged(days, preview, seconds=0):
    ts = datetime.now() - timedelta(days=days, seconds=seconds)
    return {
        "timestamp": ts.isoformat(),
        "text_preview": preview,
        "model": "seed",
        "prediction": "REAL",
        "confidence": 0.5,
        "top_words": [],
        "human_explanation": "",
    }


def test_save_prediction_caps_file_at_500_records():
    _seed(_dated_records(500))
    utils.save_prediction("brand new article text", "m", "REAL", 0.8)
    assert len(_load()) == 500


def test_save_prediction_evicts_the_single_oldest_when_one_over():
    _seed(_dated_records(500))
    utils.save_prediction("brand new article text", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "seed-0" not in previews
    assert "seed-1" in previews
    assert previews[-1] == "brand new article text"


def test_save_prediction_evicts_block_of_oldest_when_far_over_cap():
    _seed(_dated_records(650))
    utils.save_prediction("newest article body here", "m", "FAKE", 0.7)
    data = _load()
    assert len(data) == 500
    previews = [r["text_preview"] for r in data]
    assert previews[0] == "seed-151"
    assert previews[-1] == "newest article body here"


def test_save_prediction_new_record_survives_eviction():
    _seed(_dated_records(900))
    utils.save_prediction("the freshest possible article", "m", "FAKE", 0.55)
    previews = [r["text_preview"] for r in _load()]
    assert previews[-1] == "the freshest possible article"
    assert len(previews) == 500


def test_save_prediction_sorts_unordered_history_oldest_first():
    _seed(_shuffled(_dated_records(40)))
    utils.save_prediction("sorting check article text", "m", "REAL", 0.6)
    timestamps = [r["timestamp"] for r in _load()]
    assert timestamps == sorted(timestamps)


def test_save_prediction_eviction_uses_timestamp_order_not_file_order():
    # 519 seeds + 1 new = 520; the 20 oldest seeds go, whatever their
    # position in the seeded file.
    _seed(_shuffled(_dated_records(519)))
    utils.save_prediction("newest sorting article text", "m", "REAL", 0.6)
    data = _load()
    assert len(data) == 500
    previews = [r["text_preview"] for r in data]
    assert "seed-19" not in previews
    assert "seed-20" in previews
    assert previews[-1] == "newest sorting article text"


def test_history_service_caps_file_at_500_records(tmp_path):
    path = tmp_path / "svc.json"
    _seed(_dated_records(500, key="text"), path=path)
    svc = HistoryService(str(path))
    svc.save("fresh service article", "REAL", 0.7, "m")
    assert len(_load(path)) == 500


def test_history_service_evicts_oldest_first(tmp_path):
    path = tmp_path / "svc.json"
    _seed(_dated_records(560, key="text"), path=path)
    svc = HistoryService(str(path))
    svc.save("fresh service article", "REAL", 0.7, "m")
    texts = [r["text"] for r in _load(path)]
    assert texts[0] == "seed-61"
    assert texts[-1] == "fresh service article"
    assert len(texts) == 500


def test_history_service_sorts_unordered_history_oldest_first(tmp_path):
    path = tmp_path / "svc.json"
    _seed(_shuffled(_dated_records(40, key="text")), path=path)
    svc = HistoryService(str(path))
    svc.save("sorting service check", "REAL", 0.6, "m")
    timestamps = [r["timestamp"] for r in _load(path)]
    assert timestamps == sorted(timestamps)


def test_save_prediction_drops_records_older_than_90_days():
    _seed([
        _record_aged(200, "ancient"),
        _record_aged(120, "old"),
        _record_aged(10, "recent"),
    ])
    utils.save_prediction("current article text body", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "ancient" not in previews
    assert "old" not in previews
    assert "recent" in previews
    assert previews[-1] == "current article text body"


def test_save_prediction_drops_record_just_over_90_days():
    _seed([_record_aged(90, "just-expired", seconds=5)])
    utils.save_prediction("current article text body", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "just-expired" not in previews


def test_save_prediction_age_rule_ignores_count_headroom():
    # Well under the 500 cap, but every seeded record is far too old.
    _seed([_record_aged(365, f"expired-{i}") for i in range(20)])
    utils.save_prediction("current article text body", "m", "REAL", 0.8)
    data = _load()
    assert len(data) == 1
    assert data[0]["text_preview"] == "current article text body"


def test_save_prediction_drops_all_stale_seed_records_keeps_new_one():
    _seed([_record_aged(95 + i, f"stale-{i}") for i in range(12)])
    utils.save_prediction("only fresh article body", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert previews == ["only fresh article body"]


def test_save_prediction_backfills_timestamp_on_seeded_records():
    # Two seeded records with no usable timestamp + one already good; a
    # single append must leave every persisted record parseable.
    good = (datetime.now() - timedelta(days=3)).isoformat()
    _seed([
        {"text_preview": "no-timestamp-key", "prediction": "REAL",
         "confidence": 0.5, "model": "seed", "top_words": [],
         "human_explanation": ""},
        {"timestamp": None, "text_preview": "null-timestamp",
         "prediction": "REAL", "confidence": 0.5, "model": "seed",
         "top_words": [], "human_explanation": ""},
        {"timestamp": good, "text_preview": "already-stamped",
         "prediction": "REAL", "confidence": 0.5, "model": "seed",
         "top_words": [], "human_explanation": ""},
    ])
    utils.save_prediction("a brand new article body", "m", "REAL", 0.8)

    data = _load()
    assert len(data) == 4
    for record in data:
        stamp = record.get("timestamp")
        assert isinstance(stamp, str) and stamp
        datetime.fromisoformat(stamp)  # raises if not parseable
    # the record that already had a timestamp keeps it unchanged
    stamped = [r for r in data if r["text_preview"] == "already-stamped"][0]
    assert stamped["timestamp"] == good


def test_save_prediction_replaces_unparseable_timestamp_string():
    # a seeded junk timestamp string comes back parseable, not as the junk
    _seed([{
        "timestamp": "not a real date",
        "text_preview": "odd-stamp", "model": "seed", "prediction": "REAL",
        "confidence": 0.5, "top_words": [], "human_explanation": "",
    }])
    utils.save_prediction("a brand new article body", "m", "REAL", 0.8)

    odd = [r for r in _load() if r["text_preview"] == "odd-stamp"][0]
    parsed = datetime.fromisoformat(odd["timestamp"])  # raises on junk
    assert abs((datetime.now() - parsed).total_seconds()) < 300


def test_history_service_backfills_timestamp_on_seeded_records(tmp_path):
    path = tmp_path / "svc.json"
    _seed([
        {"text": "no-timestamp", "prediction": "REAL", "confidence": 0.5,
         "model": "m", "explanation": "", "top_words": []},
    ], path=path)
    svc = HistoryService(str(path))
    svc.save("current service article", "REAL", 0.6, "m")

    data = _load(path)
    assert len(data) == 2
    for record in data:
        stamp = record.get("timestamp")
        assert isinstance(stamp, str) and stamp
        datetime.fromisoformat(stamp)


def test_history_service_drops_old_records(tmp_path):
    path = tmp_path / "svc.json"
    _seed([
        {"timestamp": (datetime.now() - timedelta(days=200)).isoformat(),
         "text": "ancient", "prediction": "REAL", "confidence": 0.5,
         "model": "m", "explanation": "", "top_words": []},
        {"timestamp": (datetime.now() - timedelta(days=5)).isoformat(),
         "text": "recent", "prediction": "REAL", "confidence": 0.5,
         "model": "m", "explanation": "", "top_words": []},
    ], path=path)
    svc = HistoryService(str(path))
    svc.save("current entry", "FAKE", 0.6, "m")
    texts = [r["text"] for r in _load(path)]
    assert "ancient" not in texts
    assert "recent" in texts


def test_history_service_age_rule_can_empty_all_seed_records(tmp_path):
    path = tmp_path / "svc.json"
    _seed([
        {"timestamp": (datetime.now() - timedelta(days=400)).isoformat(),
         "text": f"old-{i}", "prediction": "REAL", "confidence": 0.5,
         "model": "m", "explanation": "", "top_words": []}
        for i in range(30)
    ], path=path)
    svc = HistoryService(str(path))
    svc.save("only survivor", "REAL", 0.9, "m")
    data = _load(path)
    assert len(data) == 1
    assert data[0]["text"] == "only survivor"


def test_save_prediction_applies_age_then_count():
    old = [_record_aged(150, f"old-{i}") for i in range(40)]
    recent = _dated_records(480)
    _seed(old + recent)
    utils.save_prediction("combined rule article text", "m", "REAL", 0.7)
    data = _load()
    previews = [r["text_preview"] for r in data]
    assert not any(p.startswith("old-") for p in previews)
    assert len(data) == 481


def test_save_prediction_combined_rules_hit_count_after_age():
    old = [_record_aged(150, f"old-{i}") for i in range(40)]
    recent = _dated_records(600)
    _seed(old + recent)
    utils.save_prediction("combined overflow article", "m", "FAKE", 0.7)
    data = _load()
    previews = [r["text_preview"] for r in data]
    assert len(data) == 500
    assert not any(p.startswith("old-") for p in previews)
    assert previews[-1] == "combined overflow article"


def test_history_service_combined_age_and_count(tmp_path):
    path = tmp_path / "svc.json"
    old = [
        {"timestamp": (datetime.now() - timedelta(days=200)).isoformat(),
         "text": f"old-{i}", "prediction": "REAL", "confidence": 0.5,
         "model": "m", "explanation": "", "top_words": []}
        for i in range(30)
    ]
    recent = _dated_records(560, key="text")
    _seed(old + recent, path=path)
    svc = HistoryService(str(path))
    svc.save("combined service article", "REAL", 0.6, "m")
    texts = [r["text"] for r in _load(path)]
    assert len(texts) == 500
    assert not any(t.startswith("old-") for t in texts)
    assert texts[-1] == "combined service article"


def test_save_prediction_honours_record_cap_env_override():
    os.environ["MAX_HISTORY_RECORDS"] = "5"
    _seed(_dated_records(10))
    utils.save_prediction("override article text body", "m", "REAL", 0.8)
    assert len(_load()) == 5


def test_save_prediction_honours_age_cap_env_override():
    os.environ["MAX_HISTORY_AGE_DAYS"] = "3"
    _seed([
        _record_aged(5, "outside-window"),
        _record_aged(1, "inside-window"),
    ])
    utils.save_prediction("override age article body", "m", "REAL", 0.8)
    previews = [r["text_preview"] for r in _load()]
    assert "outside-window" not in previews
    assert "inside-window" in previews


def test_history_service_honours_env_override(tmp_path):
    os.environ["MAX_HISTORY_RECORDS"] = "4"
    path = tmp_path / "svc.json"
    _seed(_dated_records(10, key="text"), path=path)
    svc = HistoryService(str(path))
    svc.save("env override service", "REAL", 0.5, "m")
    assert len(_load(path)) == 4


def test_env_override_takes_effect_between_two_writes():
    _seed(_dated_records(10))
    utils.save_prediction("first write no override", "m", "REAL", 0.8)
    assert len(_load()) == 11
    os.environ["MAX_HISTORY_RECORDS"] = "3"
    utils.save_prediction("second write with override", "m", "REAL", 0.8)
    assert len(_load()) == 3
