from sift import adapters
from sift.adapters.mock import MockAdapter
from sift.pipeline.orchestrator import replay_events, search_events
from sift.query.schema import StructuredQuery

Q = StructuredQuery(keywords=["rtx", "3090"], category_hint="gpu")


async def collect(source):
    return [(name, payload) async for name, payload in source]


async def test_stream_order_and_counts(session):
    events = await collect(search_events(Q))
    names = [n for n, _ in events]
    assert names[-1] == "done"
    assert names.count("platform_started") == names.count("platform_done") == 3
    listings = [p.id for n, p in events if n == "listing"]
    scored = [p.listing.id for n, p in events if n == "listing_scored"]
    assert len(listings) == 35 and sorted(listings) == sorted(scored)
    seen = set()
    for n, p in events:  # a card is always announced before it is scored
        if n == "listing":
            seen.add(p.id)
        elif n == "listing_scored":
            assert p.listing.id in seen
    full = next(p for n, p in events if n == "listing_scored" and p.listing.id == "ebay:e1")
    assert full.listing.description and len(full.listing.images) == 4 and full.listing.seller.name == "techvault_oc"
    assert events[-1][1].total == 35


async def test_broken_adapter_does_not_kill_search(session):
    adapters._instances["mock:offerup"] = MockAdapter("offerup", fail=True)
    events = await collect(search_events(Q))
    errors = [p for n, p in events if n == "platform_error"]
    assert [e.platform for e in errors] == ["offerup"] and errors[0].message
    assert {p.listing.platform for n, p in events if n == "listing_scored"} == {"ebay", "facebook"}
    assert events[-1][0] == "done"


async def test_price_filter_and_replay(session, client):
    r = client.post("/api/search", json={"text": "ps5", "query": {"keywords": ["ps5"], "max_price": 300}})
    sid = r.json()["search_id"]
    body = client.get(f"/api/search/{sid}/stream").text
    assert "event: parsed" in body and "event: done" in body and body.count("event: listing_scored") == 7
    again = client.get(f"/api/search/{sid}/stream").text  # finished search replays from the DB
    assert again.count("event: listing_scored") == 7 and "event: platform_started" not in again
    assert len(await collect(replay_events(sid))) == 8
