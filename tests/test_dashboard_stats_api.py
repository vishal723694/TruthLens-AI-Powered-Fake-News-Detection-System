"""Black-box HTTP tests for the dashboard-stats endpoints.

Everything here drives the real FastAPI application (``src.api.app:app``)
through ``fastapi.testclient.TestClient`` and observes only what a client
sees: status codes, JSON bodies, headers, the OpenAPI document. History is
seeded by writing the persisted ``history/predictions.json`` file that
``HistoryService`` reads; that shared, gitignored file is reset before and
after every test. No module the solution introduces is imported here.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import app

_HISTORY_PATH = Path("history/predictions.json")

INVALID_BUCKET_BODY = {"detail": "bucket must be 'day' or 'week'"}
OVERALL_KEYS = {"total", "fake_count", "real_count", "average_confidence"}
TREND_KEYS = {"bucket_start", "fake_count", "real_count", "average_confidence"}


@pytest.fixture(autouse=True)
def _clean_history():
    """Remove the shared history file before and after each test."""

    for _ in range(1):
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


def _record(timestamp="2026-01-01T00:00:00", prediction="REAL", confidence=0.5,
            text="alpha beta gamma", model="m1"):
    return {
        "timestamp": timestamp,
        "text": text,
        "prediction": prediction,
        "confidence": confidence,
        "model": model,
        "explanation": "",
        "top_words": [],
    }


def _seed(records):
    _HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    _HISTORY_PATH.write_text(json.dumps(records), encoding="utf-8")


# ===========================================================================
# GET /history/stats
# ===========================================================================

def test_stats_empty_history_returns_zeros(client):
    response = client.get("/history/stats")
    assert response.status_code == 200
    assert response.json() == {
        "total": 0, "fake_count": 0, "real_count": 0, "average_confidence": 0.0,
    }


def test_stats_response_is_json(client):
    response = client.get("/history/stats")
    assert response.headers["content-type"].startswith("application/json")


def test_stats_key_set_is_exactly_the_contract(client):
    _seed([_record()])
    assert set(client.get("/history/stats").json().keys()) == OVERALL_KEYS


def test_stats_value_types(client):
    _seed([_record(confidence=0.5)])
    body = client.get("/history/stats").json()
    assert isinstance(body["total"], int)
    assert isinstance(body["fake_count"], int)
    assert isinstance(body["real_count"], int)
    assert isinstance(body["average_confidence"], float)


def test_stats_single_fake_record(client):
    _seed([_record(prediction="FAKE", confidence=0.8)])
    assert client.get("/history/stats").json() == {
        "total": 1, "fake_count": 1, "real_count": 0, "average_confidence": 0.8,
    }


def test_stats_single_real_record(client):
    _seed([_record(prediction="REAL", confidence=0.42)])
    assert client.get("/history/stats").json() == {
        "total": 1, "fake_count": 0, "real_count": 1, "average_confidence": 0.42,
    }


def test_stats_many_records_counts(client):
    _seed([
        _record(prediction="FAKE", confidence=0.9),
        _record(prediction="FAKE", confidence=0.7),
        _record(prediction="REAL", confidence=0.6),
        _record(prediction="REAL", confidence=0.8),
        _record(prediction="REAL", confidence=1.0),
    ])
    body = client.get("/history/stats").json()
    assert body["total"] == 5
    assert body["fake_count"] == 2
    assert body["real_count"] == 3


def test_stats_prediction_compare_is_case_insensitive_and_trimmed(client):
    _seed([
        _record(prediction="fake"),
        _record(prediction="  Fake "),
        _record(prediction="real"),
        _record(prediction="REAL\t"),
    ])
    body = client.get("/history/stats").json()
    assert body["fake_count"] == 2
    assert body["real_count"] == 2


def test_stats_average_confidence_rounded_to_four_places(client):
    _seed([
        _record(confidence=0.11111),
        _record(confidence=0.22222),
        _record(confidence=0.33334),
    ])
    body = client.get("/history/stats").json()
    assert body["average_confidence"] == round((0.11111 + 0.22222 + 0.33334) / 3, 4)


def test_stats_non_numeric_confidence_excluded_from_average(client):
    _seed([
        _record(confidence=0.6),
        _record(confidence="n/a"),
        _record(confidence=None),
    ])
    body = client.get("/history/stats").json()
    assert body["average_confidence"] == 0.6
    assert body["total"] == 3


def test_stats_no_numeric_confidence_average_is_zero(client):
    _seed([_record(confidence="x"), _record(confidence=None)])
    body = client.get("/history/stats").json()
    assert body["average_confidence"] == 0.0
    assert body["total"] == 2


def test_stats_unknown_prediction_counts_in_total_only(client):
    _seed([_record(prediction="REAL"), _record(prediction="UNSURE")])
    body = client.get("/history/stats").json()
    assert body["total"] == 2
    assert body["fake_count"] == 0
    assert body["real_count"] == 1


def test_stats_missing_prediction_counts_in_total_only(client):
    row = _record()
    row.pop("prediction")
    _seed([row, _record(prediction="FAKE")])
    body = client.get("/history/stats").json()
    assert body["total"] == 2
    assert body["fake_count"] == 1
    assert body["real_count"] == 0


def test_stats_record_with_bad_timestamp_still_counted(client):
    _seed([_record(timestamp="broken", prediction="FAKE", confidence=0.5)])
    body = client.get("/history/stats").json()
    assert body["total"] == 1
    assert body["fake_count"] == 1
    assert body["average_confidence"] == 0.5


def test_stats_large_history(client):
    _seed([_record(prediction="FAKE", confidence=0.5) for _ in range(120)]
          + [_record(prediction="REAL", confidence=0.5) for _ in range(80)])
    body = client.get("/history/stats").json()
    assert body["total"] == 200
    assert body["fake_count"] == 120
    assert body["real_count"] == 80
    assert body["average_confidence"] == 0.5


# ===========================================================================
# GET /history/stats/trend - day bucketing
# ===========================================================================

def test_trend_day_empty_history_returns_empty_array(client):
    response = client.get("/history/stats/trend", params={"bucket": "day"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == []


def test_trend_week_empty_history_returns_empty_array(client):
    response = client.get("/history/stats/trend", params={"bucket": "week"})
    assert response.status_code == 200
    assert response.json() == []


def test_trend_day_single_bucket_shape(client):
    _seed([
        _record(timestamp="2026-03-02T08:00:00", prediction="FAKE", confidence=0.8),
        _record(timestamp="2026-03-02T20:00:00", prediction="REAL", confidence=0.6),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert isinstance(body, list) and len(body) == 1
    assert set(body[0].keys()) == TREND_KEYS
    assert body[0]["bucket_start"] == "2026-03-02"
    assert len(body[0]["bucket_start"]) == 10
    assert body[0]["fake_count"] == 1
    assert body[0]["real_count"] == 1
    assert body[0]["average_confidence"] == 0.7


def test_trend_day_multiple_buckets_sorted_oldest_first(client):
    _seed([
        _record(timestamp="2026-03-05T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-01T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-03T00:00:00", confidence=0.5),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-01", "2026-03-03", "2026-03-05"]
    for element in body:
        assert set(element.keys()) == TREND_KEYS
        assert isinstance(element["fake_count"], int)
        assert isinstance(element["real_count"], int)
        assert isinstance(element["average_confidence"], float)
        assert isinstance(element["bucket_start"], str)


def test_trend_day_boundary_splits_at_midnight(client):
    _seed([
        _record(timestamp="2026-03-01T23:59:59", prediction="FAKE", confidence=0.8),
        _record(timestamp="2026-03-02T00:00:00", prediction="REAL", confidence=0.4),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-01", "2026-03-02"]
    assert body[0]["fake_count"] == 1 and body[0]["real_count"] == 0
    assert body[1]["fake_count"] == 0 and body[1]["real_count"] == 1


def test_trend_day_skips_missing_and_unparseable_timestamps(client):
    row_no_ts = _record(prediction="REAL", confidence=0.9)
    row_no_ts.pop("timestamp")
    _seed([
        _record(timestamp="2026-03-02T09:00:00", prediction="FAKE", confidence=0.8),
        _record(timestamp="broken", prediction="FAKE", confidence=0.9),
        _record(timestamp=None, prediction="REAL", confidence=0.9),
        _record(timestamp=1700000000, prediction="REAL", confidence=0.9),
        row_no_ts,
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert len(body) == 1
    assert body[0]["bucket_start"] == "2026-03-02"
    assert body[0]["fake_count"] == 1
    assert body[0]["real_count"] == 0


def test_trend_day_all_timestamps_unusable_returns_empty(client):
    _seed([_record(timestamp="nope"), _record(timestamp=None)])
    assert client.get("/history/stats/trend", params={"bucket": "day"}).json() == []


def test_trend_day_average_confidence_rounded(client):
    _seed([
        _record(timestamp="2026-03-02T01:00:00", confidence=0.11111),
        _record(timestamp="2026-03-02T02:00:00", confidence=0.22222),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert body[0]["average_confidence"] == round((0.11111 + 0.22222) / 2, 4)


def test_trend_day_bucket_without_numeric_confidence_is_zero(client):
    _seed([
        _record(timestamp="2026-03-02T01:00:00", prediction="FAKE", confidence="bad"),
        _record(timestamp="2026-03-02T02:00:00", prediction="REAL", confidence=None),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert body[0]["average_confidence"] == 0.0
    assert body[0]["fake_count"] == 1
    assert body[0]["real_count"] == 1


def test_trend_day_counts_case_insensitive_within_bucket(client):
    _seed([
        _record(timestamp="2026-03-02T01:00:00", prediction=" fake ", confidence=0.5),
        _record(timestamp="2026-03-02T02:00:00", prediction="REAL", confidence=0.5),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert body[0]["fake_count"] == 1
    assert body[0]["real_count"] == 1


def test_trend_day_large_corpus_membership(client):
    records = []
    for day in range(1, 8):
        for _ in range(day):
            records.append(_record(timestamp=f"2026-03-0{day}T12:00:00",
                                   prediction="FAKE", confidence=0.5))
    _seed(records)
    body = client.get("/history/stats/trend", params={"bucket": "day"}).json()
    assert [b["bucket_start"] for b in body] == [f"2026-03-0{d}" for d in range(1, 8)]
    assert [b["fake_count"] for b in body] == [1, 2, 3, 4, 5, 6, 7]


# ===========================================================================
# GET /history/stats/trend - week bucketing
# ===========================================================================

def test_trend_week_groups_into_monday_keyed_buckets(client):
    _seed([
        _record(timestamp="2026-03-02T10:00:00", prediction="FAKE", confidence=0.8),  # Mon
        _record(timestamp="2026-03-05T10:00:00", prediction="REAL", confidence=0.6),  # Thu
        _record(timestamp="2026-03-08T23:00:00", prediction="REAL", confidence=0.4),  # Sun
    ])
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert len(body) == 1
    assert body[0]["bucket_start"] == "2026-03-02"
    assert body[0]["fake_count"] == 1
    assert body[0]["real_count"] == 2


def test_trend_week_boundary_sunday_and_monday_split(client):
    _seed([
        _record(timestamp="2026-03-08T23:59:59", prediction="FAKE", confidence=0.9),  # Sun
        _record(timestamp="2026-03-09T00:00:00", prediction="REAL", confidence=0.5),  # Mon
    ])
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-02", "2026-03-09"]
    assert body[0]["fake_count"] == 1
    assert body[1]["real_count"] == 1


def test_trend_week_sunday_maps_to_previous_monday(client):
    _seed([_record(timestamp="2026-03-01T12:00:00", confidence=0.5)])  # Sunday
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert body[0]["bucket_start"] == "2026-02-23"


def test_trend_week_midweek_maps_to_that_monday(client):
    _seed([_record(timestamp="2026-03-11T09:30:00", confidence=0.5)])  # Wednesday
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert body[0]["bucket_start"] == "2026-03-09"


def test_trend_week_multiple_weeks_sorted_oldest_first(client):
    _seed([
        _record(timestamp="2026-03-16T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-02T00:00:00", confidence=0.5),
        _record(timestamp="2026-03-09T00:00:00", confidence=0.5),
    ])
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert [b["bucket_start"] for b in body] == ["2026-03-02", "2026-03-09", "2026-03-16"]


def test_trend_week_element_key_set(client):
    _seed([_record(timestamp="2026-03-02T00:00:00", confidence=0.5)])
    body = client.get("/history/stats/trend", params={"bucket": "week"}).json()
    assert set(body[0].keys()) == TREND_KEYS


# ===========================================================================
# GET /history/stats/trend - invalid bucket
# ===========================================================================

@pytest.mark.parametrize("value", ["", "month", "DAY", "Week", "7", "days", "daily"])
def test_trend_invalid_bucket_value_is_400(client, value):
    response = client.get("/history/stats/trend", params={"bucket": value})
    assert response.status_code == 400
    assert response.json() == INVALID_BUCKET_BODY


def test_trend_missing_bucket_is_400(client):
    response = client.get("/history/stats/trend")
    assert response.status_code == 400
    assert response.json() == INVALID_BUCKET_BODY
    assert list(response.json().keys()) == ["detail"]


def test_trend_invalid_bucket_not_evaluated_against_history(client):
    _seed([_record(timestamp="broken")])
    assert client.get("/history/stats/trend", params={"bucket": "bad"}).status_code == 400


# ===========================================================================
# Existing routes keep working (non-regression)
# ===========================================================================

def test_home_route_unchanged(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"application": "TruthLens", "status": "running"}


def test_health_route_unchanged(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "version": "1.0.1"}


def test_predict_route_unchanged(client):
    response = client.post("/predict", json={"text": "some breaking news today", "model": "basic"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["prediction"] == "REAL"
    assert payload["confidence"] == 0.91
    assert payload["model"] == "basic"


def test_openapi_lists_new_and_existing_paths(client):
    paths = set(client.get("/openapi.json").json()["paths"].keys())
    assert {"/history/stats", "/history/stats/trend"}.issubset(paths)
    assert {"/", "/health", "/predict"}.issubset(paths)


def test_openapi_declares_bucket_query_parameter(client):
    spec = client.get("/openapi.json").json()
    params = spec["paths"]["/history/stats/trend"]["get"].get("parameters", [])
    assert any(p["name"] == "bucket" and p["in"] == "query" for p in params)


def test_stats_endpoints_reject_post(client):
    assert client.post("/history/stats").status_code == 405
    assert client.post("/history/stats/trend", params={"bucket": "day"}).status_code == 405


def test_dashboard_stats_impossible_response_field_count_canary(client):
    # Deliberately impossible: the overall response has exactly four keys.
    # Not listed in config.json; it exists so the verifier can confirm this
    # suite's real test file actually executed against a live app.
    body = client.get("/history/stats").json()
    assert len(body) == 99
