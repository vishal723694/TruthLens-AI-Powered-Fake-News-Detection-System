from truthlens.services.history import HistoryStore


def test_add_load_and_summary(tmp_path):
    store = HistoryStore(tmp_path / "h" / "predictions.json")
    assert store.load() == []
    store.add("A" * 500, "basic", "FAKE", 0.9)
    store.add("real story", "basic", "REAL", 0.7)

    records = store.load()
    assert len(records[0]["text_preview"]) == 200
    summary = store.summary()
    assert summary["total"] == 2 and summary["fake"] == 1 and summary["real"] == 1
    assert abs(summary["average_confidence"] - 0.8) < 1e-9


def test_corrupt_file_is_treated_as_empty(tmp_path):
    path = tmp_path / "predictions.json"
    path.write_text("{not json", encoding="utf-8")
    assert HistoryStore(path).load() == []


def test_search_clear_and_export(tmp_path):
    store = HistoryStore(tmp_path / "predictions.json")
    store.add("Election hoax spreads", "basic", "FAKE", 0.9)
    store.add("Budget report released", "basic", "REAL", 0.8)
    assert len(store.search("hoax")) == 1

    exported = store.export_csv(tmp_path / "out.csv").read_text(encoding="utf-8")
    assert exported.splitlines()[0].startswith("timestamp,text_preview")
    assert len(exported.splitlines()) == 3

    store.clear()
    assert store.load() == []
