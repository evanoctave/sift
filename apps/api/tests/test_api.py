import shutil

import pytest

from sift.risk import context
from sift.risk.context import WEIGHTS_PATH


def run_search(client, text="rtx 3090"):
    sid = client.post("/api/search", json={"text": text}).json()["search_id"]
    assert "event: done" in client.get(f"/api/search/{sid}/stream").text
    return sid


def test_search_parses_text_and_returns_chips(client, session):
    r = client.post("/api/search", json={"text": "rtx 3090 under $700 within 30 miles, no mining cards"})
    q = r.json()["parsed_query"]
    assert (q["max_price"], q["radius_miles"], q["exclude"]) == (700, 30, ["mining"])
    assert client.post("/api/search", json={"text": ""}).status_code == 422
    assert client.get("/api/search/nope/stream").status_code == 404


def test_listing_detail_has_report_images_seller_and_history(client, session):
    sid = run_search(client)
    d = client.get("/api/listings/offerup:o7", params={"search_id": sid}).json()
    assert d["risk"]["level"] == "high_risk" and d["match"]["score"] == 100
    assert d["images"][0]["also_in"][0] == {"listing_id": "offerup:old-suprim", "title": "MSI RTX 3090 Suprim X 24GB",
                                            "platform": "offerup", "same_seller": False, "removed": True}
    assert d["seller"]["seller"]["name"] == "Jay" and d["market"]["median"] > 0
    assert len(d["price_history"]) >= 1
    relisted = client.get("/api/listings/facebook:f7").json()
    assert relisted["images"][0]["also_in"][0]["same_seller"] is True
    assert client.get("/api/listings/ebay:nope").status_code == 404


def test_seller_timeline(client, session):
    run_search(client)
    d = client.get("/api/sellers/offerup/o_sam").json()
    counts = [x["rating_count"] for x in d["snapshots"]]
    assert counts[0] == 3 and counts[-1] == 180 and d["listings"][0]["id"] == "offerup:o8"
    assert client.get("/api/sellers/offerup/nobody").status_code == 404


def test_market_endpoint(client, session):
    m = client.get("/api/market", params={"item": "rtx 3090"}).json()
    assert m["item"] == "NVIDIA GeForce RTX 3090 24GB" and m["p25"] <= m["median"] <= m["p75"] and m["n"] >= 6
    assert m["source"].startswith("eBay active listings")
    assert client.get("/api/market", params={"item": "left-handed widget"}).status_code == 404


def test_health_settings_and_recent_searches(client, session):
    health = client.get("/api/adapters/health").json()
    assert [(h["platform"], h["status"], h["mock"]) for h in health] == [
        ("ebay", "ok", True), ("offerup", "ok", True), ("facebook", "ok", True)]
    st = client.get("/api/settings").json()
    assert st["adapter_mode"] == "mock" and st["llm_enabled"] is False and st["notify_channels"] == []
    run_search(client, "ps5 under 300")
    assert client.get("/api/searches").json()[0]["text"] == "ps5 under 300"


@pytest.fixture
def weights_file(tmp_path, monkeypatch):
    copy = tmp_path / "weights.yaml"
    shutil.copy(WEIGHTS_PATH, copy)
    monkeypatch.setattr(context, "WEIGHTS_PATH", copy)
    monkeypatch.setattr("sift.api.settings.WEIGHTS_PATH", copy)
    monkeypatch.setattr(context.load_weights, "__defaults__", (copy,))
    return copy


def test_weights_can_be_tuned_and_comments_survive(client, weights_file):
    before = client.get("/api/settings/weights").json()
    assert {"id": "script_urgency", "family": "text", "severity": "low", "weight": 6.0} in before["signals"]
    after = client.put("/api/settings/weights", json={"weights": {"script_urgency": 15, "seller_established": -12}}).json()
    got = {x["id"]: x["weight"] for x in after["signals"]}
    assert got["script_urgency"] == 15 and got["seller_established"] == -12
    text = weights_file.read_text(encoding="utf-8")
    assert text.startswith("# Trust score = base") and "# ---- price" in text
    assert client.put("/api/settings/weights", json={"weights": {"nope": 1}}).status_code == 422
    assert client.put("/api/settings/weights", json={"weights": {"script_urgency": 500}}).status_code == 422


def test_watchlist_crud(client):
    body = {"name": "3090 hunt", "query": {"keywords": ["rtx", "3090"], "max_price": 700}, "min_trust": 75}
    w = client.post("/api/watchlists", json=body).json()
    assert w["interval_min"] == 30 and w["enabled"] and w["new_matches"] == 0 and w["last_run"] is None
    assert client.post("/api/watchlists", json={**body, "interval_min": 5}).status_code == 422  # 10 minute floor
    patched = client.patch(f"/api/watchlists/{w['id']}", json={"enabled": False, "interval_min": 60}).json()
    assert patched["enabled"] is False and patched["interval_min"] == 60 and patched["name"] == "3090 hunt"
    assert len(client.get("/api/watchlists").json()) == 1
    assert client.delete(f"/api/watchlists/{w['id']}").status_code == 204
    assert client.get("/api/watchlists").json() == []
    assert client.delete(f"/api/watchlists/{w['id']}").status_code == 404
