"""History/dedupe logic, the watchlist runner and the notification channels. Mock adapters only."""

import json
from datetime import timedelta

import httpx
import pytest
from sqlmodel import select

from sift import notify, scheduler
from sift.config import get_settings
from sift.db.models import Listing, Search, SearchResult, Watchlist, WatchlistSeen, utcnow
from sift.db.session import new_session
from sift.history.dedupe import clusters, duplicates_of, mark_removed
from sift.mock_data import dataset
from sift.mock_data.dataset import L
from sift.notify import Notification
from sift.pipeline.orchestrator import search_events
from sift.query.schema import StructuredQuery

Q = StructuredQuery(keywords=["rtx", "3090"], category_hint="gpu", canonical_item="NVIDIA GeForce RTX 3090 24GB")


@pytest.fixture
def sent(monkeypatch):
    """Captures notifications instead of sending them."""
    box: list[tuple[list[str], Notification]] = []

    async def fake_send_all(channels, note):
        box.append((list(channels), note))
        return dict.fromkeys(channels)

    monkeypatch.setattr(notify, "send_all", fake_send_all)
    return box


def make_watchlist(**kw) -> int:
    with new_session() as s:
        w = Watchlist(**{"name": "3090 hunt", "query": Q.model_dump(), "min_trust": 70, "channels": ["ntfy"], **kw})
        s.add(w)
        s.commit()
        return w.id


def post(monkeypatch, *listings):
    """Adds listings to the mock marketplace, as if they had just been posted."""
    monkeypatch.setattr(dataset, "LISTINGS", [*dataset.LISTINGS, *listings])
    monkeypatch.setattr("sift.adapters.mock.LISTINGS", dataset.LISTINGS)


async def scan(q=Q):
    return {p.listing.id: p async for n, p in search_events(q) if n == "listing_scored"}


# ---------------------------------------------------------------- dedupe + removal
async def test_duplicates_are_found_by_photo_or_text_whoever_posted_them(session):
    await scan()
    assert "ebay:e3" in duplicates_of(session, "offerup:o3")  # stolen photos, re-encoded
    assert duplicates_of(session, "facebook:f4") == {"facebook:f5"}  # copy-pasted description
    assert "offerup:old-suprim" in duplicates_of(session, "offerup:o7")
    assert duplicates_of(session, "offerup:o1") == set()
    groups = clusters(session, ["offerup:o1", "facebook:f4", "facebook:f5", "offerup:o3", "ebay:e3"])
    assert sorted(map(sorted, groups)) == [["ebay:e3", "offerup:o3"], ["facebook:f4", "facebook:f5"], ["offerup:o1"]]


async def test_a_listing_missing_from_a_repeat_search_is_marked_removed(session, monkeypatch):
    with new_session() as s:
        s.add(Search(id="first", text="rtx 3090", query=Q.model_dump()))
        s.commit()
    first = {p.listing.id async for n, p in search_events(Q, "first") if n == "listing_scored"}
    assert "offerup:o2" in first
    monkeypatch.setattr("sift.adapters.mock.LISTINGS", [x for x in dataset.LISTINGS if x["id"] != "o2"])
    await scan()
    with new_session() as s:
        assert s.get_one(Listing, "offerup:o2").removed_at is not None
        assert s.get_one(Listing, "offerup:o1").removed_at is None


def test_truncated_results_never_mark_anything_removed(session):
    session.add(Search(id="a", text="x", query=Q.model_dump()))
    session.add(Listing(id="offerup:zz", platform="offerup", native_id="zz", title="RTX 3090"))
    session.add(SearchResult(search_id="a", listing_id="offerup:zz"))
    session.commit()
    assert mark_removed(session, "offerup", Q, set(), complete=False) == 0
    assert mark_removed(session, "ebay", Q, set(), complete=True) == 0  # other platform: untouched
    assert mark_removed(session, "offerup", Q, set(), complete=True) == 1


# ---------------------------------------------------------------- watchlist runner
async def test_first_run_records_a_baseline_and_sends_nothing(session, sent):
    wid = make_watchlist()
    result = await scheduler.run_watchlist(wid)
    assert sent == [] and result["notified"] == 0 and result["matches"] >= 5
    with new_session() as s:
        w = s.get_one(Watchlist, wid)
        seen = s.exec(select(WatchlistSeen).where(WatchlistSeen.watchlist_id == wid)).all()
        assert w.last_run and w.new_matches == len(seen) == result["matches"] and not any(x.notified for x in seen)


async def test_only_new_trusted_in_budget_listings_notify(session, sent, monkeypatch):
    wid = make_watchlist(max_price=700)
    await scheduler.run_watchlist(wid)
    post(monkeypatch,
         L("offerup", "new-good", "o_dana", "RTX 3090 Founders Edition 24GB", 640, 4, hours=1),
         L("offerup", "new-pricey", "o_dana", "RTX 3090 Strix 24GB", 760, 4, hours=1),
         L("facebook", "new-scam", "f_jess", "RTX 3090 24GB", 300, 2, hours=1,
           desc="RTX 3090. Zelle only, I will ship it. Gift cards also fine."),
         L("offerup", "new-3080", "o_dana", "RTX 3080 10GB", 300, 3, hours=1))
    result = await scheduler.run_watchlist(wid)
    assert result["notified"] == 1 and len(sent) == 1
    channels, note = sent[0]
    assert channels == ["ntfy"] and note.title.startswith("RTX 3090 Founders Edition 24GB: $640, trust ")
    assert "Offerup in Fullerton, CA" in note.body and "Match 100%" in note.body and "Top signal:" in note.body
    assert note.url.endswith("/offerup/item/new-good")
    await scheduler.run_watchlist(wid)
    assert len(sent) == 1  # already seen: never notified twice


async def test_same_item_on_two_platforms_notifies_once(session, sent, monkeypatch):
    wid = make_watchlist()
    await scheduler.run_watchlist(wid)
    text = ("Selling my RTX 3090 Founders Edition, bought at launch and used in a small form factor build. "
            "Runs cool and quiet, comes with the original box and the twelve pin adapter. Pickup in Brea.")
    photos = ["gpu-f1-0", "gpu-f1-1"]  # reuses existing mock photo files
    post(monkeypatch,
         L("facebook", "cross-fb", "f_maria", "RTX 3090 Founders Edition 24GB", 655, photos, desc=text, hours=1),
         L("offerup", "cross-ou", "f_maria", "RTX 3090 FE 24GB", 650, photos, desc=text, hours=1))
    result = await scheduler.run_watchlist(wid)
    assert result["notified"] <= 1 and len(sent) <= 1
    with new_session() as s:
        rows = s.exec(select(WatchlistSeen).where(WatchlistSeen.watchlist_id == wid,
                                                  WatchlistSeen.listing_id.in_(["facebook:cross-fb", "offerup:cross-ou"]))).all()
        assert len(rows) == 2 and sum(r.notified for r in rows) <= 1  # both remembered, at most one announced


async def test_platform_errors_are_recorded_and_due_logic(session, sent):
    from sift import adapters
    from sift.adapters.mock import MockAdapter

    adapters._instances["mock:facebook"] = MockAdapter("facebook", fail=True)
    wid = make_watchlist()
    await scheduler.run_watchlist(wid)
    with new_session() as s:
        w = s.get_one(Watchlist, wid)
        assert "facebook" in w.last_error
        assert not scheduler.due(w)
        w.last_run = utcnow() - timedelta(minutes=31)
        assert scheduler.due(w)
        w.enabled = False
        assert not scheduler.due(w)
    assert await scheduler.tick() == 0  # nothing due right now
    with pytest.raises(LookupError):
        await scheduler.run_watchlist(9999)


async def test_run_now_endpoint(session, sent, client):
    wid = make_watchlist()
    body = client.post(f"/api/watchlists/{wid}/run").json()
    assert body["last_run"] and body["new_matches"] >= 5 and body["total_matches"] == 0
    assert client.post("/api/watchlists/9999/run").status_code == 404


# ---------------------------------------------------------------- channels
@pytest.fixture
def http(monkeypatch):
    calls: list[httpx.Request] = []
    real = httpx.AsyncClient
    monkeypatch.setattr(notify.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(lambda r: (calls.append(r), httpx.Response(200 if "bad" not in str(r.url) else 500))[1]), **kw))
    return calls


NOTE = Notification(title="RTX 3090 FE: $650, trust 91", body="Offerup in Brea, CA. Match 100%.", url="https://x.test/1")


async def test_ntfy_and_discord_payloads(monkeypatch, http):
    monkeypatch.setenv("NTFY_URL", "https://ntfy.test/sift")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.test/api/webhooks/1/abc")
    get_settings.cache_clear()
    assert sorted(notify.configured()) == ["discord", "ntfy"]
    results = await notify.send_all(["ntfy", "discord", "email"], NOTE)
    assert results == {"ntfy": None, "discord": None, "email": "not configured in .env"}
    ntfy, discord = http
    assert str(ntfy.url) == "https://ntfy.test/sift" and ntfy.headers["title"] == NOTE.title
    assert ntfy.headers["click"] == NOTE.url and b"Match 100%" in ntfy.content
    payload = json.loads(discord.content)
    assert payload["embeds"][0] == {"title": NOTE.title, "description": NOTE.body, "url": NOTE.url}
    assert payload["allowed_mentions"] == {"parse": []}


async def test_a_failing_channel_reports_its_error_and_the_test_endpoint_surfaces_it(monkeypatch, http, client):
    monkeypatch.setenv("NTFY_URL", "https://ntfy.test/bad")
    get_settings.cache_clear()
    assert "500" in (await notify.send_all(["ntfy"], NOTE))["ntfy"]
    r = client.post("/api/settings/notify-test", json={"channel": "ntfy"})
    assert r.status_code == 502 and "ntfy" in r.json()["detail"]
    monkeypatch.setenv("NTFY_URL", "https://ntfy.test/ok")
    get_settings.cache_clear()
    assert client.post("/api/settings/notify-test", json={"channel": "ntfy"}).json() == {"detail": "Test sent through ntfy."}
    assert client.get("/api/settings").json()["notify_channels"] == ["ntfy"]


async def test_email_channel(monkeypatch):
    sent_mail = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent_mail.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self):
            sent_mail.append("tls")

        def login(self, user, password):
            sent_mail.append(("login", user))

        def send_message(self, msg):
            sent_mail.append(msg)

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    for k, v in dict(SMTP_HOST="smtp.test", SMTP_USER="me@test", SMTP_PASSWORD="pw", SMTP_TO="you@test").items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    assert await notify.send_all(["email"], NOTE) == {"email": None}
    msg = sent_mail[-1]
    assert sent_mail[:3] == [("connect", "smtp.test", 587), "tls", ("login", "me@test")]
    assert msg["Subject"] == f"Sift: {NOTE.title}" and msg["To"] == "you@test" and NOTE.url in msg.get_content()
