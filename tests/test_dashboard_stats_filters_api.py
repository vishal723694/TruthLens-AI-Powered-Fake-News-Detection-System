"""Black-box HTTP tests for the dashboard-stats filtering, grouping and
gap-filling behaviour.

Like ``test_dashboard_stats_api.py`` these drive the real FastAPI app
through ``TestClient`` and seed the persisted ``history/predictions.json``
file directly; nothing the solution introduces is imported. The shared
history file is reset before and after every test.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import app

_HISTORY_PATH = Path("history/predictions.json")

OVERALL_KEYS = {"total", "fake_count", "real_count", "average_confidence"}
GROUP_KEYS = {"key", "total", "fake_count", "real_count", "average_confidence"}
TREND_KEYS = {"bucket_start", "fake_count", "real_count", "average_confidence"}


@pytest.fixture(autouse=True)
def _clean_history():
    if _HISTORY_PATH.exists():
        try:
            _HISTORY_PATH.unlink()
        except OSError:
            pass
    yield
    if _HISTORY_PATH.exists():
        try:
            _HISTORY_PATH.unlink()
        except OSError:
            pass


@pytest.fixture
def client():
    return TestClient(app)


def _record(timestamp="2026-03-02T09:00:00", prediction="REAL", confidence=0.5,
            text="alpha beta gamma", model="m1"):
    row = {
        "timestamp": timestamp,
        "text": text,
        "prediction": prediction,
        "confidence": confidence,
        "model": model,
        "explanation": "",
        "top_words": [],
    }
    return row


def _seed(records):
    _HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    _HISTORY_PATH.write_text(json.dumps(records), encoding="utf-8")


# ===========================================================================
# /history/stats - filtering
# ===========================================================================

def test_filter_model_exact_match(client):
    _seed([
        _record(model="alpha", prediction="FAKE", confidence=0.9),
        _record(model="alpha", prediction="REAL", confidence=0.5),
        _record(model="beta", prediction="REAL", confidence=0.7),
    ])
    body = client.get("/history/stats", params={"model": "alpha"}).json()
    assert body == {"total": 2, "fake_count": 1, "real_count": 1, "average_confidence": 0.7}


def test_filter_model_no_match_is_all_zeros(client):
    _seed([_record(model="alpha")])
    body = client.get("/history/stats", params={"model": "zeta"}).json()
    assert body == {"total": 0, "fake_count": 0, "real_count": 0, "average_confidence": 0.0}


def test_filter_model_match_is_case_and_whitespace_sensitive(client):
    _seed([
        _record(model="alpha", prediction="FAKE", confidence=0.9),
        _record(model="Alpha", prediction="REAL", confidence=0.5),
        _record(model="alpha ", prediction="REAL", confidence=0.7),
        _record(model=" alpha", prediction="FAKE", confidence=0.3),
    ])
    body = client.get("/history/stats", params={"model": "alpha"}).json()
    assert body == {"total": 1, "fake_count": 1, "real_count": 0, "average_confidence": 0.9}

def test_filter_prediction_case_insensitive(client):
    _seed([
        _record(prediction="FAKE", confidence=0.8),
        _record(prediction="fake", confidence=0.6),
        _record(prediction="REAL", confidence=0.4),
    ])
    body = client.get("/history/stats", params={"prediction": " Fake "}).json()
    assert body["total"] == 2
    assert body["fake_count"] == 2
    assert body["real_count"] == 0


def test_filter_start_is_inclusive_lower_bound(client):
    _seed([
        _record(timestamp="2026-03-01T23:59:59", prediction="FAKE", confidence=0.9),
        _record(timestamp="2026-03-02T00:00:00", prediction="REAL", confidence=0.5),
        _record(timestamp="2026-03-03T00:00:00", prediction="REAL", confidence=0.5),
    ])
    body = client.get("/history/stats", params={"start": "2026-03-02T00:00:00"}).json()
    assert body["total"] == 2
    assert body["fake_count"] == 0


def test_filter_end_is_inclusive_upper_bound(client):
    _seed([
        _record(timestamp="2026-03-02T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-02T12:00:00", confidence=0.5),
        _record(timestamp="2026-03-03T00:00:01", confidence=0.5),
    ])
    body = client.get("/history/stats", params={"end": "2026-03-02T12:00:00"}).json()
    assert body["total"] == 2

def test_filter_time_bound_drops_unparseable_timestamp(client):
    _seed([
        _record(timestamp="2026-03-02T09:00:00", confidence=0.5),
        _record(timestamp="broken", confidence=0.5),
        _record(timestamp=None, confidence=0.5),
    ])
    assert client.get("/history/stats").json()["total"] == 3
    assert client.get("/history/stats", params={"start": "2026-01-01T00:00:00"}).json()["total"] == 1
    assert client.get("/history/stats", params={"end": "2027-01-01T00:00:00"}).json()["total"] == 1


def test_filter_min_confidence_inclusive(client):
    _seed([
        _record(confidence=0.4), _record(confidence=0.5), _record(confidence=0.9),
    ])
    body = client.get("/history/stats", params={"min_confidence": "0.5"}).json()
    assert body["total"] == 2


def test_filter_max_confidence_inclusive(client):
    _seed([
        _record(confidence=0.4), _record(confidence=0.5), _record(confidence=0.9),
    ])
    body = client.get("/history/stats", params={"max_confidence": "0.5"}).json()
    assert body["total"] == 2


def test_filter_confidence_range(client):
    _seed([_record(confidence=c) for c in (0.1, 0.3, 0.5, 0.7, 0.9)])
    body = client.get(
        "/history/stats", params={"min_confidence": "0.3", "max_confidence": "0.7"}
    ).json()
    assert body["total"] == 3


def test_filter_confidence_bound_drops_non_numeric_confidence(client):
    _seed([
        _record(confidence=0.6),
        _record(confidence="n/a"),
        _record(confidence=None),
    ])
    assert client.get("/history/stats").json()["total"] == 3
    assert client.get("/history/stats", params={"min_confidence": "0.0"}).json()["total"] == 1
    assert client.get("/history/stats", params={"max_confidence": "1.0"}).json()["total"] == 1


def test_filters_combine_with_and(client):
    _seed([
        _record(timestamp="2026-03-02T00:00:00", prediction="FAKE", confidence=0.8, model="a"),
        _record(timestamp="2026-03-02T00:00:00", prediction="FAKE", confidence=0.8, model="b"),
        _record(timestamp="2026-03-09T00:00:00", prediction="FAKE", confidence=0.8, model="a"),
        _record(timestamp="2026-03-02T00:00:00", prediction="REAL", confidence=0.8, model="a"),
    ])
    body = client.get(
        "/history/stats",
        params={
            "model": "a",
            "prediction": "FAKE",
            "start": "2026-03-01T00:00:00",
            "end": "2026-03-05T00:00:00",
            "min_confidence": "0.5",
        },
    ).json()
    assert body == {"total": 1, "fake_count": 1, "real_count": 0, "average_confidence": 0.8}


def test_filtered_average_is_recomputed_and_rounded(client):
    _seed([
        _record(model="a", confidence=0.11111),
        _record(model="a", confidence=0.22222),
        _record(model="b", confidence=0.99999),
    ])
    body = client.get("/history/stats", params={"model": "a"}).json()
    assert body["average_confidence"] == round((0.11111 + 0.22222) / 2, 4)

# ===========================================================================
# /history/stats - filter validation (status only; exact wording not contractual)
# ===========================================================================

@pytest.mark.parametrize("params", [
    {"start": "not-a-date"},
    {"end": "2026-13-40T99:99:99"},
    {"start": "2026-03-05T00:00:00", "end": "2026-03-01T00:00:00"},
    {"min_confidence": "abc"},
    {"max_confidence": "not-a-number"},
    {"min_confidence": "1.5"},
    {"max_confidence": "-0.2"},
    {"min_confidence": "0.9", "max_confidence": "0.1"},
    {"prediction": "maybe"},
    {"group_by": "day"},
    {"group_by": "timestamp"},
])
def test_stats_invalid_filter_is_400_with_detail(client, params):
    _seed([_record()])
    response = client.get("/history/stats", params=params)
    assert response.status_code == 400
    assert "detail" in response.json()

# ===========================================================================
# /history/stats - group_by
# ===========================================================================

def test_group_by_prediction_shape(client):
    _seed([
        _record(prediction="FAKE", confidence=0.1),
        _record(prediction="FAKE", confidence=0.2),
        _record(prediction="FAKE", confidence=0.2),
        _record(prediction="REAL", confidence=0.5),
    ])
    body = client.get("/history/stats", params={"group_by": "prediction"}).json()
    assert set(body.keys()) == {"total", "groups"}
    assert body["total"] == 4
    assert [g["key"] for g in body["groups"]] == ["FAKE", "REAL"]
    for group in body["groups"]:
        assert set(group.keys()) == GROUP_KEYS
    fake = body["groups"][0]
    assert fake == {"key": "FAKE", "total": 3, "fake_count": 3, "real_count": 0,
                    "average_confidence": 0.1667}  # (0.1+0.2+0.2)/3 = 0.16666..., 4 places


def test_group_by_model_per_group_counts_and_rounded_average(client):
    _seed([
        _record(model="alpha", prediction="FAKE", confidence=0.1),
        _record(model="alpha", prediction="FAKE", confidence=0.2),
        _record(model="alpha", prediction="REAL", confidence=0.2),
        _record(model="beta", prediction="REAL", confidence=0.8),
    ])
    body = client.get("/history/stats", params={"group_by": "model"}).json()
    assert body["total"] == 4
    alpha = next(g for g in body["groups"] if g["key"] == "alpha")
    assert alpha == {
        "key": "alpha", "total": 3, "fake_count": 2, "real_count": 1,
        "average_confidence": 0.1667,  # (0.1 + 0.2 + 0.2) / 3 = 0.16666..., 4 places
    }
    beta = next(g for g in body["groups"] if g["key"] == "beta")
    assert beta["fake_count"] == 0
    assert beta["real_count"] == 1
    assert beta["average_confidence"] == 0.8


def test_group_by_model_non_numeric_confidence_excluded_from_group_average(client):
    _seed([
        _record(model="alpha", prediction="FAKE", confidence=0.4),
        _record(model="alpha", prediction="REAL", confidence="n/a"),
        _record(model="alpha", prediction="REAL", confidence=None),
    ])
    alpha = client.get("/history/stats", params={"group_by": "model"}).json()["groups"][0]
    assert alpha["key"] == "alpha"
    assert alpha["total"] == 3
    assert alpha["fake_count"] == 1
    assert alpha["real_count"] == 2
    assert alpha["average_confidence"] == 0.4


def test_group_order_is_total_desc_then_key_asc(client):
    _seed(
        [_record(model="b") for _ in range(2)]
        + [_record(model="a") for _ in range(2)]
        + [_record(model="c") for _ in range(1)]
    )
    body = client.get("/history/stats", params={"group_by": "model"}).json()
    assert [g["key"] for g in body["groups"]] == ["a", "b", "c"]


def test_group_missing_model_goes_under_unknown(client):
    no_model = _record()
    no_model.pop("model")
    _seed([_record(model="alpha"), no_model, _record(model="", )])
    body = client.get("/history/stats", params={"group_by": "model"}).json()
    keys = [g["key"] for g in body["groups"]]
    assert "unknown" in keys
    unknown = next(g for g in body["groups"] if g["key"] == "unknown")
    assert unknown["total"] == 2


def test_group_prediction_blank_or_missing_goes_under_unknown(client):
    missing = _record()
    missing.pop("prediction")
    _seed([
        _record(prediction="REAL"),
        _record(prediction=""),
        _record(prediction="   "),
        missing,
    ])
    body = client.get("/history/stats", params={"group_by": "prediction"}).json()
    assert body["groups"][-1]["key"] == "unknown"
    assert next(g for g in body["groups"] if g["key"] == "unknown")["total"] == 3


def test_group_prediction_unrecognized_label_goes_under_unknown(client):
    _seed([
        _record(prediction="REAL", confidence=0.5),
        _record(prediction="FAKE", confidence=0.5),
        _record(prediction="UNSURE", confidence=0.5),
        _record(prediction="maybe", confidence=0.5),
    ])
    body = client.get("/history/stats", params={"group_by": "prediction"}).json()
    keys = [g["key"] for g in body["groups"]]
    assert set(keys) == {"FAKE", "REAL", "unknown"}
    assert keys[-1] == "unknown"
    unknown = next(g for g in body["groups"] if g["key"] == "unknown")
    assert unknown["total"] == 2
    assert unknown["fake_count"] == 0 and unknown["real_count"] == 0


def test_group_unknown_sorts_last_even_with_highest_count(client):
    rows = [_record(model="alpha")]
    for _ in range(5):
        r = _record()
        r.pop("model")
        rows.append(r)
    _seed(rows)
    body = client.get("/history/stats", params={"group_by": "model"}).json()
    assert body["groups"][-1]["key"] == "unknown"
    assert body["groups"][-1]["total"] == 5
    assert body["groups"][0]["key"] == "alpha"


def test_group_by_combines_with_filters(client):
    _seed([
        _record(model="a", prediction="FAKE", confidence=0.9),
        _record(model="a", prediction="REAL", confidence=0.2),
        _record(model="b", prediction="FAKE", confidence=0.9),
    ])
    body = client.get(
        "/history/stats", params={"group_by": "model", "min_confidence": "0.5"}
    ).json()
    assert body["total"] == 2
    assert [g["key"] for g in body["groups"]] == ["a", "b"]
    assert all(g["total"] == 1 for g in body["groups"])


def test_group_average_confidence_zero_when_no_numeric_in_group(client):
    _seed([
        _record(model="a", confidence="x"),
        _record(model="a", confidence=None),
        _record(model="b", confidence=0.8),
    ])
    body = client.get("/history/stats", params={"group_by": "model"}).json()
    a = next(g for g in body["groups"] if g["key"] == "a")
    assert a["average_confidence"] == 0.0
    assert a["total"] == 2


def test_group_by_empty_history(client):
    assert client.get("/history/stats", params={"group_by": "model"}).json() == {
        "total": 0, "groups": []
    }


# ===========================================================================
# /history/stats/trend - fill_gaps
# ===========================================================================

def test_trend_default_has_no_gap_buckets(client):
    _seed([
        _record(timestamp="2026-03-01T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-04T00:00:00", confidence=0.5),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-01", "2026-03-04"]


def test_trend_fill_gaps_false_is_accepted_and_matches_omission(client):
    _seed([
        _record(timestamp="2026-03-01T00:00:00", prediction="FAKE", confidence=0.5),
        _record(timestamp="2026-03-04T00:00:00", prediction="REAL", confidence=0.5),
    ])
    omitted = client.get("/history/stats/trend", params={"bucket": "day"})
    explicit = client.get(
        "/history/stats/trend", params={"bucket": "day", "fill_gaps": "false"}
    )
    assert explicit.status_code == 200
    assert explicit.json() == omitted.json()
    assert [b["bucket_start"] for b in explicit.json()] == ["2026-03-01", "2026-03-04"]


def test_trend_fill_gaps_day_inserts_zero_buckets(client):
    _seed([
        _record(timestamp="2026-03-01T00:00:00", prediction="FAKE", confidence=0.8),
        _record(timestamp="2026-03-04T00:00:00", prediction="REAL", confidence=0.4),
    ])
    body = client.get(
        "/history/stats/trend", params={"bucket": "day", "fill_gaps": "true"}
    ).json()
    assert [b["bucket_start"] for b in body] == [
        "2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04",
    ]
    assert body[1] == {"bucket_start": "2026-03-02", "fake_count": 0,
                       "real_count": 0, "average_confidence": 0.0}
    assert body[2] == {"bucket_start": "2026-03-03", "fake_count": 0,
                       "real_count": 0, "average_confidence": 0.0}
    assert body[0]["fake_count"] == 1
    assert body[3]["real_count"] == 1


def test_trend_fill_gaps_week_steps_by_seven_days(client):
    _seed([
        _record(timestamp="2026-03-02T00:00:00", confidence=0.5),   # Mon
        _record(timestamp="2026-03-23T00:00:00", confidence=0.5),   # Mon, 3 weeks later
    ])
    body = client.get(
        "/history/stats/trend", params={"bucket": "week", "fill_gaps": "true"}
    ).json()
    assert [b["bucket_start"] for b in body] == [
        "2026-03-02", "2026-03-09", "2026-03-16", "2026-03-23",
    ]
    assert body[1]["fake_count"] == 0 and body[1]["real_count"] == 0
    assert body[2]["average_confidence"] == 0.0


def test_trend_fill_gaps_single_bucket_has_no_extra(client):
    _seed([_record(timestamp="2026-03-02T00:00:00", confidence=0.5)])
    body = client.get(
        "/history/stats/trend", params={"bucket": "day", "fill_gaps": "true"}
    ).json()
    assert len(body) == 1
    assert body[0]["bucket_start"] == "2026-03-02"


def test_trend_fill_gaps_empty_history_is_empty(client):
    for value in ("true", "false"):
        body = client.get(
            "/history/stats/trend", params={"bucket": "day", "fill_gaps": value}
        ).json()
        assert body == []


def test_trend_fill_gaps_still_omits_unparseable_timestamps(client):
    _seed([
        _record(timestamp="2026-03-01T00:00:00", confidence=0.5),
        _record(timestamp="broken", confidence=0.5),
        _record(timestamp="2026-03-03T00:00:00", confidence=0.5),
    ])
    body = client.get(
        "/history/stats/trend", params={"bucket": "day", "fill_gaps": "true"}
    ).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    assert body[0]["real_count"] == 1
    assert body[1]["real_count"] == 0

@pytest.mark.parametrize("value", ["maybe", "yes", "1", "True", "0", ""])
def test_trend_invalid_fill_gaps_is_400(client, value):
    _seed([_record()])
    response = client.get(
        "/history/stats/trend", params={"bucket": "day", "fill_gaps": value}
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "fill_gaps must be 'true' or 'false'"}


def test_trend_bad_bucket_with_fill_gaps_is_400(client):
    _seed([_record()])
    response = client.get(
        "/history/stats/trend", params={"bucket": "month", "fill_gaps": "true"}
    )
    assert response.status_code == 400
