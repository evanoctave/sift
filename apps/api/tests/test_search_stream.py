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
    assert len(listings) == 35 and sorted(listings) == sorted(set(scored))  # re-scores repeat an id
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


# What each planted scam in the mock dataset must be caught for (and a few honest listings that must not be).
PLANTED = {
    "ebay:e10": {"price_far_below_market", "seller_new_account_high_value", "image_stock"},
    "ebay:e11": {"item_box_only"},
    "ebay:e12": {"item_for_parts"},
    "ebay:e13": {"seller_category_spread", "seller_many_same_item", "seller_new_account_high_value"},
    "offerup:o3": {"image_reused_other_seller", "seller_new_account_high_value"},
    "offerup:o4": {"offplatform_payment", "obfuscated_contact", "script_shipping_only_local"},
    "offerup:o6": {"text_vague", "image_few"},
    "offerup:o7": {"history_reposted_new_seller", "image_reused_other_seller", "text_copied_other_seller"},
    "offerup:o8": {"history_rating_jump"},
    "offerup:o9": {"item_spec_mismatch"},
    "offerup:o10": {"image_screenshot"},
    "facebook:f3": {"payment_gift_card", "script_military", "script_deposit", "script_third_party", "script_urgency"},
    "facebook:f4": {"verification_code_request", "text_copied_other_seller"},
    "facebook:f5": {"verification_code_request", "text_copied_by_newer"},  # f5 was posted before f4
    "facebook:f6": {"seller_location_mismatch"},
    "facebook:f7": {"history_delete_repost", "price_drop_after_relist"},
    "facebook:f9": {"item_defect"},
}
HONEST = ["ebay:e1", "ebay:e3", "ebay:e5", "offerup:o1", "offerup:o2", "facebook:f1", "facebook:f2"]


async def test_every_planted_scam_is_caught_and_honest_listings_are_not(session):
    q = Q.model_copy(update=dict(canonical_item="NVIDIA GeForce RTX 3090 24GB", exclude=["mining"]))
    final = {p.listing.id: p async for n, p in search_events(q) if n == "listing_scored"}
    for lid, expected in PLANTED.items():
        got = {x.id for x in final[lid].risk.signals}
        assert expected <= got, f"{lid}: missing {expected - got}"
    for lid in ("ebay:e10", "offerup:o3", "offerup:o4", "offerup:o7", "facebook:f3", "facebook:f4"):
        assert final[lid].risk.level == "high_risk", lid
    for lid in ("facebook:f3", "facebook:f4", "ebay:e11"):  # critical signals cap the score
        assert final[lid].risk.trust_score <= 25 and final[lid].risk.hard_flags
    for lid in HONEST:
        report = final[lid].risk
        assert not [x.id for x in report.signals if x.weight > 0], f"{lid}: {[x.id for x in report.signals]}"
        assert report.trust_score >= 78
    hidden = {lid for lid, p in final.items() if p.match.hidden_reason}
    # the two mining cards (listings saying "never mined on" stay visible) and the empty box, which is not a 3090
    assert hidden == {"ebay:e14", "offerup:o5", "ebay:e11"}
    assert "not what you searched for" in final["ebay:e11"].match.hidden_reason
    assert final["ebay:e8"].match.score <= 45 and final["ebay:e9"].match.score <= 25  # 3090 Ti, 3080
