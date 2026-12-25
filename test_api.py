"""Fast tests with a pretend model, so they run without Ollama.

Run:  .venv\\Scripts\\python -m pytest -q
"""
import json

import pytest
from fastapi.testclient import TestClient

import api
from stage2_evaluate import BomV2, parse_price, parse_quantity

BOM = "GSK-11 gasket sheet .... 1 doz @ $2.10 each\nIMP-90 impeller .... 2 @ $61.00"


def reply(quantity_text):
    return BomV2(lines=[{"part_number": "GSK-11", "description": "gasket sheet",
                         "quantity_text": quantity_text, "price_text": "$2.10 each"}])


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "TRACES", tmp_path / "traces.jsonl")
    monkeypatch.setattr(api, "ask", lambda prompt, schema: reply("1 doz"))
    return TestClient(api.app)


def test_python_converts_units():
    assert parse_quantity("1 doz") == 12
    assert parse_quantity("2 packs of 25") == 50
    assert parse_quantity("TBD") is None
    assert parse_price("$3.00 per 10") == pytest.approx(0.30)


def test_good_row_and_missing_row(client):
    data = client.post("/extract", json={"text": BOM}).json()
    rows = {row["part_number"]: row for row in data["rows"]}
    assert data["status"] == "needs_approval"
    assert rows["GSK-11"]["quantity"] == 12 and not rows["GSK-11"]["needs_check"]
    assert rows["IMP-90"]["needs_check"]  # the pretend model skipped it


def test_blank_quantity_is_flagged(client, monkeypatch):
    monkeypatch.setattr(api, "ask", lambda prompt, schema: reply(None))
    row = client.post("/extract", json={"text": BOM}).json()["rows"][0]
    assert row["quantity"] is None and "Quantity missing" in row["why_check"]


def test_empty_text_is_refused(client):
    assert client.post("/extract", json={"text": "   "}).status_code == 422


def test_model_down_gives_503_and_a_trace(client, monkeypatch):
    def down(prompt, schema):
        raise ConnectionError
    monkeypatch.setattr(api, "ask", down)
    assert client.post("/extract", json={"text": BOM}).status_code == 503
    assert json.loads(api.TRACES.read_text())["result"] == "model not available"
