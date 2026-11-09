import pytest
from fastapi.testclient import TestClient

from truthlens.api import routes
from truthlens.api.app import app


@pytest.fixture
def client(predictor):
    app.dependency_overrides[routes.get_predictor] = lambda: predictor
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_predict_uses_the_model(client):
    fake = client.post("/predict", json={"text": "fake hoax conspiracy scam designed to mislead"})
    real = client.post("/predict", json={"text": "official verified report with evidence from the agency"})
    assert fake.status_code == real.status_code == 200
    assert fake.json()["prediction"] == "FAKE"
    assert real.json()["prediction"] == "REAL"


def test_predict_can_return_explanation(client):
    body = client.post("/predict", json={"text": "fake hoax with no evidence at all", "explain": True}).json()
    assert body["top_fake_words"] and body["top_fake_words"][0]["word"]


def test_predict_rejects_too_short_text(client):
    assert client.post("/predict", json={"text": "hi"}).status_code == 422


def test_predict_returns_503_without_model(monkeypatch, tmp_path):
    monkeypatch.setenv("TRUTHLENS_MODELS_DIR", str(tmp_path))
    routes._cached_predictor.cache_clear()
    try:
        response = TestClient(app).post("/predict", json={"text": "some long enough text"})
    finally:
        routes._cached_predictor.cache_clear()
    assert response.status_code == 503


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "healthy" and "model_loaded" in body
