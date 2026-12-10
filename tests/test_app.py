from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path):
    test_db = tmp_path / "test_animals.db"
    app.state.db_path = test_db
    init_db(test_db)
    with TestClient(app) as c:
        yield c


def test_species_loaded(client: TestClient):
    res = client.get("/api/species")
    assert res.status_code == 200
    data = res.json()["species"]
    assert len(data) >= 4
    ids = {item["id"] for item in data}
    assert {"cat", "dog", "crow", "bee", "dolphin"}.issubset(ids)


def test_cat_greeting_interpretation_and_sources(client: TestClient):
    res = client.post(
        "/api/analyze",
        json={
            "species_id": "cat",
            "signal_type": "поза",
            "signal_text": "хвост трубой и кончик загнут",
            "context_text": "встреча хозяина у двери",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "matched"
    assert body["primary"]["rule_id"] == "rule_cat_tail_up"
    assert body["primary"]["confidence"] >= 0.80
    assert len(body["alternatives"]) >= 1
    assert "Bradshaw" in body["primary"]["source"]["authors"]


def test_insufficient_data_for_empty_species(client: TestClient):
    res = client.post(
        "/api/analyze",
        json={
            "species_id": "dolphin",
            "signal_type": "звук",
            "signal_text": "щелчки и свист",
            "context_text": "охота",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "insufficient_data"
    assert body["primary"] is None


def test_insufficient_data_for_unknown_signal(client: TestClient):
    res = client.post(
        "/api/analyze",
        json={
            "species_id": "cat",
            "signal_type": "движение",
            "signal_text": "делает сальто в воздухе",
            "context_text": "",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "insufficient_data"
    assert body["primary"] is None


def test_adaptation_requires_evidence_and_resets(client: TestClient):
    # Без обоснования адаптация отклоняется (422)
    bad = client.post(
        "/api/adapt",
        json={"rule_id": "rule_bee_waggle", "delta": 0.1, "evidence": "ок"},
    )
    assert bad.status_code == 422

    # С обоснованием сохраняется и меняет уверенность
    before = client.post(
        "/api/analyze",
        json={
            "species_id": "bee",
            "signal_type": "движение",
            "signal_text": "виляющий танец восьмеркой",
            "context_text": "улей",
        },
    ).json()["primary"]["confidence"]

    ok = client.post(
        "/api/adapt",
        json={
            "rule_id": "rule_bee_waggle",
            "delta": 0.12,
            "evidence": "Повторное наблюдение на пасеке при наличии нектара",
        },
    )
    assert ok.status_code == 200

    after = client.post(
        "/api/analyze",
        json={
            "species_id": "bee",
            "signal_type": "движение",
            "signal_text": "виляющий танец восьмеркой",
            "context_text": "улей",
        },
    ).json()
    assert after["primary"]["is_adapted"] is True
    assert after["primary"]["confidence"] >= before

    # Полный сброс возвращает исходный вес
    reset = client.post("/api/adapt/reset")
    assert reset.status_code == 200
    restored = client.post(
        "/api/analyze",
        json={
            "species_id": "bee",
            "signal_type": "движение",
            "signal_text": "виляющий танец восьмеркой",
            "context_text": "улей",
        },
    ).json()
    assert restored["primary"]["is_adapted"] is False
    assert restored["primary"]["confidence"] == before
