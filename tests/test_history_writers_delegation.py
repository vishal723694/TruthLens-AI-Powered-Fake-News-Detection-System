"""Both history writers obey one retention policy and route through one
store.  Every test is black box: it drives a real writer or reader
through its public entry point (``save_prediction`` / ``load_history`` /
``clear_history`` or the matching ``HistoryService`` methods) and
inspects only ``history/predictions.json`` or the value returned.  A
writer keeping its own private, non-pruning file would fail these.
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
def _clean_env():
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


# -- writer adapters: one append to the shared history file ----------------

def _write_via_utils(text):
    utils.save_prediction(text, "model", "REAL", 0.5)


def _write_via_service(text):
    HistoryService(str(HISTORY_FILE)).save(text, "REAL", 0.5, "model")


WRITERS = [
    pytest.param(_write_via_utils, id="utils.save_prediction"),
    pytest.param(_write_via_service, id="HistoryService.save"),
]


# -- seeding helpers ------------------------------------------------------

def _seed(records):
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(records), encoding="utf-8")


def _recent(count, *, start_days_ago=10):
    base = datetime.now() - timedelta(days=start_days_ago)
    return [
        {"timestamp": (base + timedelta(seconds=i)).isoformat(),
         "prediction": "REAL", "confidence": 0.5}
        for i in range(count)
    ]


def _aged(days):
    return {"timestamp": (datetime.now() - timedelta(days=days)).isoformat(),
            "prediction": "REAL", "confidence": 0.5}


def _load():
    return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))


def _times(records):
    return [r["timestamp"] for r in records]


# -- count cap ----------------------------------------------------------

@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_caps_file_at_five_hundred(write_one):
    _seed(_recent(600))
    write_one("a fresh article body text")
    assert len(_load()) == 500


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_evicts_the_oldest_records_first(write_one):
    seed = _recent(560)
    _seed(seed)
    write_one("a fresh article body text")
    kept = _load()
    assert len(kept) == 500
    # 560 seeded + 1 new = 561; the 61 earliest seeded records are dropped
    seed_times = sorted(r["timestamp"] for r in seed)
    assert min(_times(kept)) == seed_times[61]


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_result_is_sorted_oldest_first(write_one):
    seed = _recent(520)
    _seed(list(reversed(seed)))
    write_one("a fresh article body text")
    times = _times(_load())
    assert times == sorted(times)


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_below_cap_still_trims_nothing_but_stays_sorted(write_one):
    seed = _recent(30)
    _seed(list(reversed(seed)))
    write_one("a fresh article body text")
    loaded = _load()
    assert len(loaded) == 31
    assert _times(loaded) == sorted(_times(loaded))


# -- age cap ----------------------------------------------------------

@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_drops_records_older_than_ninety_days(write_one):
    _seed([_aged(200), _aged(120), _aged(10)])
    write_one("a current article body text")
    loaded = _load()
    assert len(loaded) == 2
    cutoff = datetime.now() - timedelta(days=90)
    assert all(datetime.fromisoformat(t) >= cutoff for t in _times(loaded))


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_age_rule_can_empty_every_seeded_record(write_one):
    _seed([_aged(365) for _ in range(25)])
    write_one("the only survivor article")
    assert len(_load()) == 1


# -- environment overrides ------------------------------------------------

@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_honours_record_cap_environment_override(write_one):
    os.environ["MAX_HISTORY_RECORDS"] = "6"
    _seed(_recent(20))
    write_one("an override article body text")
    assert len(_load()) == 6


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_honours_age_cap_environment_override(write_one):
    os.environ["MAX_HISTORY_AGE_DAYS"] = "3"
    _seed([_aged(9), _aged(1)])
    write_one("an override article body text")
    loaded = _load()
    assert len(loaded) == 2
    cutoff = datetime.now() - timedelta(days=3)
    assert all(datetime.fromisoformat(t) >= cutoff for t in _times(loaded))


# -- the two writers agree with each other ------------------------------

def test_both_writers_reach_the_same_count_from_the_same_start():
    seed = _recent(640)

    _seed(list(seed))
    _write_via_utils("article via utils")
    count_utils = len(_load())

    HISTORY_FILE.unlink()
    _seed(list(seed))
    _write_via_service("article via service")
    count_service = len(_load())

    assert count_utils == count_service == 500


def test_both_writers_apply_the_same_age_cutoff():
    seed = [_aged(200), _aged(100), _aged(80), _aged(5)]

    _seed(list(seed))
    _write_via_utils("article via utils")
    survivors_utils = len(_load())

    HISTORY_FILE.unlink()
    _seed(list(seed))
    _write_via_service("article via service")
    survivors_service = len(_load())

    # only the 80-day and 5-day seeds survive, plus the new record
    assert survivors_utils == survivors_service == 3


# -- one shared store: a write through one writer is seen, already pruned,
#    through the other writer's read path. Only passes if both share the
#    same underlying store.

def _service_load():
    return HistoryService(str(HISTORY_FILE)).load()


def test_utils_writes_are_visible_and_pruned_through_history_service_read():
    os.environ["MAX_HISTORY_RECORDS"] = "10"
    for i in range(25):
        _write_via_utils(f"utils article number {i}")

    via_service = _service_load()
    via_utils = utils.load_history()
    assert len(via_service) == 10          # pruning happened
    assert via_service == via_utils        # and both read paths agree


def test_history_service_writes_are_visible_and_pruned_through_utils_read():
    os.environ["MAX_HISTORY_RECORDS"] = "8"
    svc = HistoryService(str(HISTORY_FILE))
    for i in range(20):
        svc.save(f"service article number {i}", "REAL", 0.5, "model")

    via_utils = utils.load_history()
    assert len(via_utils) == 8
    assert via_utils == svc.load()


def test_age_pruning_by_one_writer_is_seen_by_the_other():
    _seed([_aged(200), _aged(150)])          # both well past the 90-day cap
    _write_via_utils("a single fresh article")

    via_service = _service_load()
    assert len(via_service) == 1             # the two ancient seeds are gone
    assert via_service == utils.load_history()


def test_a_pruned_write_from_one_writer_replaces_what_the_other_reads():
    # stale seed + capped burst via utils; the service read path shows the
    # burst pruned and the stale record gone - only if one shared store.
    os.environ["MAX_HISTORY_RECORDS"] = "12"
    _seed([_aged(400)])
    for i in range(30):
        _write_via_utils(f"burst article {i}")

    via_service = _service_load()
    assert len(via_service) == 12
    assert via_service == utils.load_history()
    assert all(
        datetime.fromisoformat(t) >= datetime.now() - timedelta(days=90)
        for t in _times(via_service)
    )


def test_write_read_and_clear_all_cross_between_the_two_writer_paths():
    # write, read AND clear share one store: what one writer path does is
    # at once visible through the other, retention already applied.
    os.environ["MAX_HISTORY_RECORDS"] = "5"

    # write past the cap via utils; read the pruned result via the service
    _seed(_recent(20))
    for i in range(12):
        _write_via_utils(f"utils write {i}")
    assert len(_service_load()) == 5
    assert _service_load() == utils.load_history()

    # write past the cap via the service; read via utils
    HISTORY_FILE.unlink()
    svc = HistoryService(str(HISTORY_FILE))
    for i in range(12):
        svc.save(f"service write {i}", "REAL", 0.5, "model")
    assert len(utils.load_history()) == 5
    assert utils.load_history() == svc.load()

    # clear via the service -> utils read path sees it empty
    svc.clear()
    assert utils.load_history() == []

    # clear via utils -> service read path sees it empty
    _write_via_utils("one more before clearing")
    assert len(_service_load()) == 1
    utils.clear_history()
    assert _service_load() == []


# -- read + clear entry points route through the shared store too, each
#    failing before it exists: both read paths normalise a non-array file
#    to [], utils clear writes into a missing dir (the store makes
#    parents), and both save paths cap + atomically rewrite.

def test_non_array_history_file_reads_as_empty_through_both_writer_paths():
    HISTORY_FILE.write_text('{"not": "a list"}', encoding="utf-8")
    assert utils.load_history() == []
    assert HistoryService(str(HISTORY_FILE)).load() == []


def test_clear_history_via_utils_recreates_a_missing_history_dir():
    import shutil
    if HISTORY_FILE.parent.exists():
        shutil.rmtree(HISTORY_FILE.parent)
    utils.clear_history()
    assert HISTORY_FILE.exists()
    assert json.loads(HISTORY_FILE.read_text(encoding="utf-8")) == []


def test_both_writers_prune_and_write_atomically_black_box():
    for writer in (_write_via_utils, _write_via_service):
        if HISTORY_FILE.exists():
            HISTORY_FILE.unlink()
        os.environ["MAX_HISTORY_RECORDS"] = "7"
        _seed(_recent(40))
        writer("a fresh article body text")

        assert list(HISTORY_FILE.parent.glob("*.tmp")) == []
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        assert isinstance(data, list) and len(data) == 7
        assert _times(data) == sorted(_times(data))


@pytest.mark.parametrize("write_one", WRITERS)
def test_writer_age_check_follows_the_shared_set_time_source(write_one):
    # set_time_source only reaches a save path that routes its age check
    # through the shared store.
    from src.history_store import set_time_source
    _seed(_recent(3, start_days_ago=1))
    set_time_source(lambda: datetime.now() + timedelta(days=10000))
    try:
        write_one("a fresh article body text")
    finally:
        set_time_source(None)
    assert _load() == []          # advanced clock ages out every record
