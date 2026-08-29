"""Unit coverage for the shared retention layer (``src.history_store``):
``prune_records``, the ``HistoryStore`` object, the config surface and
the atomic-write behaviour.  All fail before the layer exists.
"""

import json
import os
from datetime import datetime, timedelta

import pytest

from src.history_store import HistoryStore, set_time_source
from src.history_store.config import (
    MAX_HISTORY_AGE_DAYS,
    MAX_HISTORY_RECORDS,
    get_max_history_age_days,
    get_max_history_records,
)
from src.history_store.retention import prune_records, would_evict


NOW = datetime(2024, 6, 1, 12, 0, 0)


def _record(offset_days=0, offset_seconds=0, **extra):
    ts = NOW - timedelta(days=offset_days, seconds=offset_seconds)
    rec = {"timestamp": ts.isoformat(), "prediction": "REAL", "confidence": 0.5}
    rec.update(extra)
    return rec


@pytest.fixture(autouse=True)
def _reset_retention_env():
    saved = {
        name: os.environ.get(name)
        for name in ("MAX_HISTORY_RECORDS", "MAX_HISTORY_AGE_DAYS")
    }
    for name in saved:
        os.environ.pop(name, None)
    yield
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture(autouse=True)
def _fixed_clock():
    """Freeze the age-pruning clock to NOW via the documented
    ``set_time_source`` hook so these tests are deterministic."""
    set_time_source(lambda: NOW)
    try:
        yield
    finally:
        set_time_source(None)


@pytest.fixture
def target_path(tmp_path):
    return tmp_path / "predictions.json"


@pytest.fixture
def store(target_path):
    return HistoryStore(target_path)


@pytest.fixture
def _clean_shared_history_file():
    """Reset the process-wide default history file around a test."""
    from src.history_store.paths import HISTORY_FILE

    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    yield HISTORY_FILE
    if HISTORY_FILE.exists():
        HISTORY_FILE.unlink()
    for leftover in HISTORY_FILE.parent.glob("*.tmp"):
        leftover.unlink()


def test_default_record_cap_is_500():
    assert MAX_HISTORY_RECORDS == 500


def test_default_age_cap_is_90_days():
    assert MAX_HISTORY_AGE_DAYS == 90


def test_get_max_history_records_default():
    assert get_max_history_records() == 500


def test_get_max_history_age_days_default():
    assert get_max_history_age_days() == 90


def test_env_override_record_cap():
    os.environ["MAX_HISTORY_RECORDS"] = "12"
    assert get_max_history_records() == 12


def test_env_override_age_cap():
    os.environ["MAX_HISTORY_AGE_DAYS"] = "7"
    assert get_max_history_age_days() == 7


def test_env_override_blank_falls_back():
    os.environ["MAX_HISTORY_RECORDS"] = "   "
    assert get_max_history_records() == 500


def test_env_override_non_integer_falls_back():
    os.environ["MAX_HISTORY_RECORDS"] = "many"
    assert get_max_history_records() == 500


def test_env_override_float_string_falls_back():
    os.environ["MAX_HISTORY_AGE_DAYS"] = "9.5"
    assert get_max_history_age_days() == 90


def test_env_override_zero_falls_back():
    os.environ["MAX_HISTORY_RECORDS"] = "0"
    assert get_max_history_records() == 500


def test_env_override_negative_falls_back():
    # below the "at least 1" floor -> ignored, default used
    os.environ["MAX_HISTORY_RECORDS"] = "-5"
    assert get_max_history_records() == 500
    os.environ["MAX_HISTORY_AGE_DAYS"] = "-1"
    assert get_max_history_age_days() == 90


def test_prune_empty_list_returns_empty():
    assert prune_records([], now=NOW) == []


def test_prune_one_over_cap_drops_single_oldest():
    recs = [_record(offset_seconds=1000 - i, idx=i) for i in range(51)]
    out = prune_records(recs, max_records=50, max_age_days=365, now=NOW)
    assert len(out) == 50
    kept = {r["idx"] for r in out}
    assert 0 not in kept
    assert 50 in kept


def test_prune_many_over_cap_drops_the_oldest_block():
    recs = [_record(offset_seconds=5000 - i, idx=i) for i in range(200)]
    out = prune_records(recs, max_records=120, max_age_days=365, now=NOW)
    assert len(out) == 120
    kept = [r["idx"] for r in out]
    assert kept == list(range(80, 200))


def test_prune_uses_default_cap_when_not_supplied():
    recs = [_record(offset_seconds=100000 - i, idx=i) for i in range(640)]
    out = prune_records(recs, max_age_days=100000, now=NOW)
    assert len(out) == 500
    assert out[0]["idx"] == 140
    assert out[-1]["idx"] == 639


def test_prune_result_is_oldest_first():
    recs = [_record(offset_seconds=i, idx=i) for i in range(30)]
    out = prune_records(recs, max_records=10, max_age_days=365, now=NOW)
    times = [r["timestamp"] for r in out]
    assert times == sorted(times)


def test_prune_does_not_mutate_input():
    recs = [_record(offset_seconds=1000 - i, idx=i) for i in range(60)]
    snapshot = list(recs)
    prune_records(recs, max_records=10, max_age_days=365, now=NOW)
    assert recs == snapshot
    assert len(recs) == 60


def test_prune_stable_for_identical_timestamps():
    recs = [_record(offset_seconds=0, idx=i) for i in range(20)]
    out = prune_records(recs, max_records=5, max_age_days=365, now=NOW)
    assert [r["idx"] for r in out] == [15, 16, 17, 18, 19]


def test_prune_drops_record_older_than_age_cap():
    recs = [_record(offset_days=200, idx="old"), _record(offset_days=1, idx="new")]
    out = prune_records(recs, max_records=100, now=NOW)
    assert [r["idx"] for r in out] == ["new"]


def test_prune_keeps_record_just_under_age_cap():
    recs = [_record(offset_days=89, idx="keep")]
    out = prune_records(recs, max_records=100, now=NOW)
    assert [r["idx"] for r in out] == ["keep"]


def test_prune_keeps_record_exactly_at_age_cap():
    recs = [_record(offset_days=90, idx="edge")]
    out = prune_records(recs, max_records=100, now=NOW)
    assert [r["idx"] for r in out] == ["edge"]


def test_prune_drops_record_one_second_past_age_cap():
    recs = [_record(offset_days=90, offset_seconds=1, idx="gone")]
    out = prune_records(recs, max_records=100, now=NOW)
    assert out == []


def test_prune_age_rule_independent_of_count_rule():
    recs = [_record(offset_days=200, idx=i) for i in range(3)]
    recs += [_record(offset_days=1, idx="fresh")]
    out = prune_records(recs, max_records=1000, max_age_days=90, now=NOW)
    assert [r["idx"] for r in out] == ["fresh"]


def test_prune_age_then_count_combination():
    old = [_record(offset_days=120, idx=f"old{i}") for i in range(10)]
    recent = [_record(offset_days=1, offset_seconds=100 - i, idx=f"r{i}")
              for i in range(10)]
    out = prune_records(old + recent, max_records=4, max_age_days=90, now=NOW)
    assert len(out) == 4
    assert all(r["idx"].startswith("r") for r in out)


def test_prune_all_records_expired_returns_empty():
    recs = [_record(offset_days=365, idx=i) for i in range(5)]
    assert prune_records(recs, now=NOW) == []


def test_prune_none_timestamp_treated_as_now():
    recs = [{"idx": "none", "timestamp": None}]
    out = prune_records(recs, max_records=100, max_age_days=1, now=NOW)
    assert [r["idx"] for r in out] == ["none"]


def test_prune_replaces_unparseable_timestamp_string_with_now():
    # unparseable timestamp -> survivor carries a real parseable one (now),
    # and the caller's own dict is left untouched
    original = {"idx": "junk", "timestamp": "last thursday"}
    out = prune_records([original], max_records=100, max_age_days=1, now=NOW)
    assert [r["idx"] for r in out] == ["junk"]
    assert out[0]["timestamp"] == NOW.isoformat()
    datetime.fromisoformat(out[0]["timestamp"])
    assert original["timestamp"] == "last thursday"


def test_prune_without_now_uses_the_installed_clock():
    # no now= argument: prune_records must read "now" from the same clock
    # HistoryStore does, which set_time_source has frozen to NOW here.
    recent = {"timestamp": NOW.isoformat(), "idx": "live"}
    stale = {"timestamp": (NOW - timedelta(days=400)).isoformat(), "idx": "stale"}
    out = prune_records([stale, recent])
    assert [r["idx"] for r in out] == ["live"]


def test_set_time_source_none_restores_the_system_clock():
    set_time_source(lambda: NOW)              # frozen far in the past
    set_time_source(None)                     # ... and then restored
    # a record the real clock would call "just written" is not expired
    fresh = {"timestamp": datetime.now().isoformat(), "idx": "fresh"}
    assert prune_records([fresh]) == [fresh]


def test_would_evict_counts_removed_records():
    recs = [_record(offset_seconds=1000 - i) for i in range(60)]
    assert would_evict(recs, max_records=50, max_age_days=365, now=NOW) == 10
    aged = [_record(offset_days=200), _record(offset_days=200), _record(offset_days=5)]
    assert would_evict(aged, max_records=100, max_age_days=90, now=NOW) == 2


def test_store_read_missing_file_returns_empty(store):
    assert store.read() == []


def test_store_read_corrupt_file_returns_empty(tmp_path):
    path = tmp_path / "predictions.json"
    path.write_text("{ not json", encoding="utf-8")
    assert HistoryStore(path).read() == []


def test_store_read_does_not_prune(tmp_path):
    path = tmp_path / "predictions.json"
    payload = [_record(offset_days=500, idx=i) for i in range(3)]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert len(HistoryStore(path).read()) == 3


def test_store_append_creates_file(store, target_path):
    store.append({"timestamp": NOW.isoformat(), "prediction": "REAL"})
    assert target_path.exists()
    assert len(store.read()) == 1


def test_store_append_adds_missing_timestamp(store):
    store.append({"prediction": "REAL"})
    written = store.read()
    assert written[0]["timestamp"] == NOW.isoformat()


def test_store_append_keeps_caller_timestamp(store):
    supplied = (NOW - timedelta(days=2)).isoformat()
    store.append({"prediction": "REAL", "timestamp": supplied})
    assert store.read()[0]["timestamp"] == supplied


def test_store_append_enforces_count_cap(store):
    os.environ["MAX_HISTORY_RECORDS"] = "5"
    for i in range(12):
        store.append(_record(offset_seconds=100 - i, idx=i))
    assert len(store.read()) == 5


def test_store_append_enforces_age_cap(store):
    store.write([_record(offset_days=200, idx="old")])
    store.append(_record(offset_days=1, idx="new"))
    assert [r["idx"] for r in store.read()] == ["new"]


def test_store_write_prunes_before_persisting(store):
    os.environ["MAX_HISTORY_RECORDS"] = "10"
    recs = [_record(offset_seconds=500 - i, idx=i) for i in range(40)]
    store.write(recs)
    assert len(store.read()) == 10


def test_store_write_persists_oldest_first(store):
    recs = [_record(offset_seconds=i, idx=i) for i in range(6)]
    store.write(list(reversed(recs)))
    idxs = [r["idx"] for r in store.read()]
    assert idxs == [5, 4, 3, 2, 1, 0]


def test_store_clear_empties_file(store):
    store.append({"timestamp": NOW.isoformat(), "idx": 1})
    store.clear()
    assert store.read() == []


def test_store_clear_on_absent_history_yields_empty_read(store):
    store.clear()
    assert store.read() == []


def test_store_with_no_arguments_uses_the_shared_history_file(_clean_shared_history_file):
    shared = _clean_shared_history_file
    HistoryStore().append({"timestamp": NOW.isoformat(), "idx": 1})
    assert shared.exists()
    assert HistoryStore().read()[0]["idx"] == 1


def test_store_accepts_string_path(tmp_path):
    target = tmp_path / "as_str.json"
    HistoryStore(str(target)).append({"timestamp": NOW.isoformat(), "idx": 1})
    assert target.exists()


def test_repeated_writes_leave_no_temp_files_and_a_complete_history_file(store, target_path):
    # Black box: after many writes, no leftover temp file and the history
    # file is always one complete parseable array with every record.
    for i in range(25):
        store.append(_record(offset_seconds=25 - i, idx=i))

    assert list(target_path.parent.glob("*.tmp")) == []

    data = json.loads(target_path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) == 25
    assert [r["idx"] for r in data] == list(range(25))  # oldest-first, none lost


def test_append_backfills_missing_timestamp_on_a_preexisting_record(store, target_path):
    target_path.write_text(
        json.dumps([
            {"prediction": "REAL", "confidence": 0.5},          # no timestamp key
            {"timestamp": None, "prediction": "FAKE", "confidence": 0.9},
        ]),
        encoding="utf-8",
    )
    store.append({"prediction": "REAL", "confidence": 0.1})

    written = store.read()
    assert len(written) == 3
    for record in written:
        stamped = record["timestamp"]
        assert isinstance(stamped, str) and stamped
        # every persisted record now has a parseable timestamp
        assert isinstance(datetime.fromisoformat(stamped), datetime)


def test_write_replaces_content_rather_than_appending(store):
    store.write([_record(offset_seconds=1, idx="first")])
    store.write([_record(offset_seconds=2, idx="second")])
    written = store.read()
    assert len(written) == 1
    assert written[0]["idx"] == "second"


def test_atomic_write_json_helper_creates_parent_dirs(tmp_path):
    from src.history_store.atomic import atomic_write_json

    nested = tmp_path / "deep" / "nested" / "predictions.json"
    atomic_write_json(nested, [{"idx": 1}])
    assert nested.exists()
    assert json.loads(nested.read_text(encoding="utf-8")) == [{"idx": 1}]


def test_atomic_write_json_failed_write_keeps_the_previous_file_intact(tmp_path, monkeypatch):
    # Failure path of the "only ever observed complete" promise: force the
    # write of B to raise; A must survive on disk byte-for-byte, no temp.
    import builtins
    from src.history_store.atomic import atomic_write_json

    target = tmp_path / "predictions.json"
    a = [{"timestamp": "2024-01-01T00:00:00", "id": "A"}]
    atomic_write_json(target, a)
    bytes_a = target.read_bytes()

    real_open = builtins.open
    here = str(tmp_path)

    def sabotaged_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        if any(c in str(mode) for c in "wxa") and str(file).startswith(here):
            handle.close()
            raise OSError("injected mid-write failure")
        return handle

    monkeypatch.setattr(builtins, "open", sabotaged_open)
    with pytest.raises(OSError):
        atomic_write_json(target, [{"id": "B"}])
    monkeypatch.undo()

    assert target.read_bytes() == bytes_a
    assert json.loads(target.read_text(encoding="utf-8")) == a
    assert list(tmp_path.glob("*.tmp")) == []
