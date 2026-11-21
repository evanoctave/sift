"""Every risk signal: one case where it must fire and one where it must not. Plus score computation."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, select

from sift.api.schemas import MarketOut
from sift.db.models import Listing, ListingImage, Seller, SellerSnapshot, utcnow
from sift.db.session import new_session
from sift.history.snapshots import snapshot_listing, update_text_signature
from sift.query.schema import StructuredQuery
from sift.risk import market as market_mod
from sift.risk.context import WEIGHTS_PATH, load_weights
from sift.risk.engine import assess, evaluate_match, hidden_reason
from sift.risk.review import Inconsistency, LlmReview

Q = StructuredQuery(keywords=["rtx", "3090"], category_hint="gpu", canonical_item="NVIDIA GeForce RTX 3090 24GB")
MARKET = MarketOut(item="x", median=700, p25=650, p75=750, n=10, source="test", prices=[], updated_at=utcnow())
GOOD_TEXT = ("Bought new two years ago and used only for gaming. Comes with the original box and all cables. "
             "Happy to demo it at pickup.")
_n = 0


@pytest.fixture
def s():
    with new_session() as session:
        yield session


def mk(s: Session, title="NVIDIA RTX 3090 24GB", desc=GOOD_TEXT, price=700.0, platform="offerup", seller="auto",
       photos=3, hashes=None, size=(800, 600), location="Fullerton, CA", fetched=True, **seller_kw) -> Listing:
    """A listing + seller that fires no warning by default; each test changes one thing."""
    global _n
    _n += 1
    seller = f"auto{_n}" if seller == "auto" else seller  # a fresh seller per listing unless the test names one
    sid = f"{platform}:{seller}"
    if seller and not s.get(Seller, sid):
        kw = dict(joined=utcnow().date() - timedelta(days=400), rating=4.6, rating_count=12, fetched_at=utcnow())
        s.add(Seller(id=sid, platform=platform, **{**kw, **seller_kw}))
    row = Listing(id=f"{platform}:L{_n}", platform=platform, native_id=f"L{_n}", title=title, description=desc,
                  price=price, location=location, seller_id=sid if seller else None,
                  detail_fetched_at=utcnow() if fetched else None)
    s.add(row)
    for i in range(photos):
        # distinct pseudo-random 64-bit hashes unless the test supplies its own
        h = hashes[i] if hashes else f"{(_n * 0x9E3779B97F4A7C15 + i * 0xC2B2AE3D27D4EB4F) % 2**64:016x}"
        s.add(ListingImage(listing_id=row.id, url=f"u{i}", phash=h, dhash=h, width=size[0], height=size[1]))
    s.commit()
    if desc is not GOOD_TEXT:  # the shared boilerplate is not registered, so defaults never look copied
        update_text_signature(s, row)
        s.commit()
    return row


def ids(s: Session, listing: Listing, market=MARKET, q=Q, **kw) -> set[str]:
    return {x.id for x in assess(s, listing, q, market, **kw).signals}


def test_baseline_listing_fires_no_warnings(s):
    report = assess(s, mk(s), Q, MARKET)
    assert [x.id for x in report.signals if x.weight > 0] == []
    assert report.trust_score >= 78 and report.level in ("ok", "trusted") and report.hard_flags == []


# ---------------------------------------------------------------- text
TEXT_POSITIVE = [
    ("Zelle or Cash App only", "offplatform_payment"),
    ("payment by PayPal friends and family", "offplatform_payment"),
    ("venmo F&F accepted", "offplatform_payment"),
    ("you can pay with eBay gift cards", "payment_gift_card"),
    ("steam cards accepted", "payment_gift_card"),
    ("I will text you a Google Voice code to verify", "verification_code_request"),
    ("please send the 6 digit verification code", "verification_code_request"),
    ("wire transfer or western union", "payment_wire_crypto"),
    ("I only accept payment in bitcoin", "payment_wire_crypto"),
    ("text me at seven one four five five five 0142", "obfuscated_contact"),
    ("email j dot mill3r at gmail dot com", "obfuscated_contact"),
    ("email me at deals@example.com", "offplatform_contact"),
    ("call 714-555-0199 anytime", "offplatform_contact"),
    ("WhatsApp me for faster reply", "offplatform_contact"),
    ("telegram @fastdeals_oc", "offplatform_contact"),
    ("I am deployed with the military", "script_military"),
    ("currently out of state for work", "script_military"),
    ("need a $100 deposit to hold it", "script_deposit"),
    ("first to pay gets it", "script_deposit"),
    ("serious buyers only, send your number", "script_send_number"),
    ("selling my husband's card", "script_third_party"),
    ("must go today!", "script_urgency"),
    ("shipping only, no meetups", "script_shipping_only_local"),
]
TEXT_NEGATIVE = [
    ("No Zelle, cash in person only", "offplatform_payment"),
    ("no gift cards, don't ask", "payment_gift_card"),
    ("I will not send a verification code to anyone", "verification_code_request"),
    ("was used for crypto mining for a year", "payment_wire_crypto"),
    ("five fans, three power cables included", "obfuscated_contact"),
    ("message me here with any questions", "offplatform_contact"),
    ("model number 3090-24G-P5-3987, great temps", "offplatform_contact"),
    ("not deployed anywhere, local seller", "script_military"),
    ("no deposit needed, pay when you see it", "script_deposit"),
    ("my card has been great", "script_third_party"),
    ("available today or tomorrow", "script_urgency"),
    ("local pickup preferred, can also ship", "script_shipping_only_local"),
]


@pytest.mark.parametrize("text,signal", TEXT_POSITIVE)
def test_text_signal_fires(s, text, signal):
    assert signal in ids(s, mk(s, desc=f"{GOOD_TEXT} {text}."))


@pytest.mark.parametrize("text,signal", TEXT_NEGATIVE)
def test_text_signal_does_not_fire(s, text, signal):
    assert signal not in ids(s, mk(s, desc=f"{GOOD_TEXT} {text}."))


def test_shipping_only_is_normal_on_ebay(s):
    assert "script_shipping_only_local" not in ids(s, mk(s, platform="ebay", desc=GOOD_TEXT + " Shipping only."))


def test_evidence_quotes_the_exact_phrase(s):
    report = assess(s, mk(s, desc=GOOD_TEXT + " Zelle or Cash App only."), Q, MARKET)
    sig = next(x for x in report.signals if x.id == "offplatform_payment")
    assert "Zelle" in sig.evidence and sig.family == "text" and sig.severity == "high" and sig.source == "rule"


def test_vague_description(s):
    assert "text_vague" in ids(s, mk(s, desc="works. no lowballs"))
    assert "text_vague" in ids(s, mk(s, desc=None))
    assert "text_vague" not in ids(s, mk(s))
    assert "text_vague" not in ids(s, mk(s, desc=None, fetched=False))  # search-result stub: not judged yet


def test_copied_text_needs_a_different_seller(s):
    text = "Excellent condition item fully tested and working. Comes from a clean pet free smoke free home. " * 2
    first = mk(s, desc=text, seller="a")
    first.posted_at = utcnow() - timedelta(days=1)
    s.add(first)
    s.commit()
    assert "text_copied_other_seller" not in ids(s, first)
    assert "text_copied_other_seller" not in ids(s, mk(s, desc=text, seller="a"))  # same seller reusing own text
    copy = mk(s, desc=text, seller="b", platform="facebook", price=430)
    report = assess(s, copy, Q, MARKET)
    sig = next(x for x in report.signals if x.id == "text_copied_other_seller")
    assert "100%" in sig.evidence and "offerup" in sig.evidence
    assert "text_copied_by_newer" in ids(s, first)  # the original is told, not penalised
    assert "text_copied_other_seller" not in ids(s, first)


# ---------------------------------------------------------------- price
@pytest.mark.parametrize("price,expected", [
    (350, "price_far_below_market"), (384, "price_far_below_market"), (450, "price_below_market"),
    (489, "price_below_market"), (700, "price_in_market_range"), (600, None), (900, None)])
def test_price_vs_market(s, price, expected):
    got = ids(s, mk(s, price=price)) & {"price_far_below_market", "price_below_market", "price_in_market_range"}
    assert got == ({expected} if expected else set())


def test_price_signals_need_a_market_and_a_matching_item(s):
    assert not ids(s, mk(s, price=300), market=None) & {"price_far_below_market", "price_below_market"}
    # a 3080 at $300 is not a suspiciously cheap 3090
    assert "price_far_below_market" not in ids(s, mk(s, title="EVGA RTX 3080 10GB", price=300))


def test_round_price_only_counts_next_to_other_warnings(s):
    assert "price_too_round" not in ids(s, mk(s, price=650))
    assert "price_too_round" in ids(s, mk(s, price=650, desc=GOOD_TEXT + " Zelle only."))
    assert "price_too_round" not in ids(s, mk(s, price=640, desc=GOOD_TEXT + " Zelle only."))


# ---------------------------------------------------------------- images
def test_same_photo_under_a_different_seller(s):
    h = ["00ff00ff00ff00ff", "ff00ff00ff00ff00", "0f0f0f0f0f0f0f0f"]
    original = mk(s, seller="owner", platform="ebay", hashes=h, title="ASUS RTX 3090 Strix")
    original.posted_at = utcnow() - timedelta(days=2)
    s.add(original)
    s.commit()
    assert "image_reused_other_seller" not in ids(s, original)
    assert "image_reused_other_seller" not in ids(s, mk(s, seller="owner", platform="ebay", hashes=h))  # own photos
    near = ["00ff00ff00ff00fe", "ff00ff00ff00ff01", "0f0f0f0f0f0f0f0e"]  # 1 bit off each: a re-encode
    thief = mk(s, seller="thief", hashes=near, price=420)  # far cheaper than the original: not a cross-post
    sig = next(x for x in assess(s, thief, Q, MARKET).signals if x.id == "image_reused_other_seller")
    assert "ASUS RTX 3090 Strix" in sig.evidence and "ebay" in sig.evidence and sig.severity == "high"
    # the victim is told, but not penalised
    victim = assess(s, original, Q, MARKET)
    told = next(x for x in victim.signals if x.id == "image_copied_by_newer")
    assert told.weight == 0 and "image_reused_other_seller" not in {x.id for x in victim.signals}


def test_cross_posting_is_not_treated_as_theft(s):
    """One seller, two platforms: accounts cannot be linked, so similar price + not a new account decides."""
    h = ["0123456789abcdef", "fedcba9876543210", "00ff11ee22dd33cc"]
    text = "Selling my card, bought at launch and used in a small build. Runs cool and quiet, with box. " * 2
    first = mk(s, seller="maria-fb", platform="facebook", hashes=h, desc=text, price=655)
    first.posted_at = utcnow() - timedelta(hours=5)
    s.add(first)
    s.commit()
    second = mk(s, seller="maria-ou", platform="offerup", hashes=h, desc=text, price=650)
    got = ids(s, second)
    assert {"image_cross_posted", "text_cross_posted"} <= got
    assert not got & {"image_reused_other_seller", "text_copied_other_seller"}
    # the same photos from a brand-new account, or at a very different price, are still flagged
    newbie = mk(s, seller="fresh-ou", platform="offerup", hashes=h, price=650, joined=days_ago(2))
    assert "image_reused_other_seller" in ids(s, newbie)
    cheap = mk(s, seller="cheap-ou", platform="offerup", hashes=h, price=380)
    assert "image_reused_other_seller" in ids(s, cheap)
    same_site = mk(s, seller="other-fb", platform="facebook", hashes=h, price=650)
    assert "image_reused_other_seller" in ids(s, same_site)


def test_photo_count_and_screenshot(s):
    assert "image_none" in ids(s, mk(s, photos=0))
    assert "image_few" in ids(s, mk(s, photos=1))
    assert not ids(s, mk(s, photos=3)) & {"image_none", "image_few", "image_screenshot"}
    assert "image_none" not in ids(s, mk(s, photos=0, fetched=False))
    assert "image_screenshot" in ids(s, mk(s, size=(390, 844)))
    assert "image_screenshot" not in ids(s, mk(s, size=(600, 800)))  # ordinary portrait photo


def test_stock_image(session):
    """Uses the real mock dataset: e10's only photo is the manufacturer image."""
    from sift.pipeline.images import MOCK_IMAGE_DIR, hash_image

    info = hash_image((MOCK_IMAGE_DIR / "stock-gpu.jpg").read_bytes())
    stock = mk(session, photos=1, hashes=[info.phash])
    img = session.exec(select(ListingImage).where(ListingImage.listing_id == stock.id)).one()
    img.dhash = info.dhash
    session.add(img)
    session.commit()
    sig = next(x for x in assess(session, stock, Q, MARKET).signals if x.id == "image_stock")
    assert "no photo of the actual unit" in sig.title and "stock-gpu.jpg" in sig.evidence
    assert "image_stock" not in ids(session, mk(session))


# ---------------------------------------------------------------- seller
def days_ago(n: int):
    return utcnow().date() - timedelta(days=n)


def test_new_account(s):
    assert "seller_new_account_high_value" in ids(s, mk(s, seller="n1", joined=days_ago(3), rating_count=0))
    cheap = mk(s, seller="n2", joined=days_ago(3), price=40, title="HDMI cable")
    assert ids(s, cheap, market=None, q=StructuredQuery(keywords=["hdmi", "cable"])) >= {"seller_new_account"}
    old = ids(s, mk(s, seller="old", joined=days_ago(400)))
    assert not old & {"seller_new_account_high_value", "seller_new_account"}


def test_feedback(s):
    assert "seller_no_feedback" in ids(s, mk(s, seller="f0", rating_count=0, rating=None))
    assert "seller_low_feedback" in ids(s, mk(s, seller="f1", platform="ebay", feedback_pct=88.5, rating_count=23))
    assert "seller_low_feedback" in ids(s, mk(s, seller="f2", rating=3.2, rating_count=9))
    assert "seller_low_feedback" not in ids(s, mk(s, seller="f3", platform="ebay", feedback_pct=99.2, rating_count=500))
    assert "seller_low_feedback" not in ids(s, mk(s, seller="f4", rating=1.0, rating_count=1))  # one bad review


def test_many_units_and_category_spread(s):
    farm = mk(s, seller="farm", joined=days_ago(9), rating_count=3, active_listings=35,
              other_titles=["RTX 3090 24GB"] * 12 + ["iPhone 15 Pro"] * 10 + ["PS5 Disc Edition"] * 5)
    assert ids(s, farm) >= {"seller_many_same_item", "seller_category_spread"}
    stated = mk(s, seller="st", title="RTX 3090 24GB - 12 available")
    assert "seller_many_same_item" in ids(s, stated)
    shop = mk(s, seller="shop", joined=days_ago(2000), rating=4.9, rating_count=800, active_listings=40,
              other_titles=["RTX 3090 24GB"] * 12 + ["iPhone 15 Pro"] * 10 + ["PS5 Disc Edition"] * 5)
    assert not ids(s, shop) & {"seller_many_same_item", "seller_category_spread"}  # an old shop is just a shop


def test_location_mismatch_is_facebook_only_and_by_state(s):
    assert "seller_location_mismatch" in ids(s, _fb(s, "Houston, TX"))
    assert "seller_location_mismatch" not in ids(s, _fb(s, "Brea, CA"))


def _fb(s: Session, seller_location: str) -> Listing:
    row = mk(s, platform="facebook", seller=f"fb-{seller_location}", location="Anaheim, CA")
    seller = s.get_one(Seller, row.seller_id)
    seller.location = seller_location
    s.add(seller)
    s.commit()
    return row


def test_reassuring_signals_add_points(s):
    plain = assess(s, mk(s, seller="p"), Q, None)
    trusted = assess(s, mk(s, seller="t", platform="ebay", joined=days_ago(2900), feedback_pct=99.6,
                           rating_count=12840, badges=["Top Rated Seller"]), Q, None)
    assert {"seller_established", "seller_verified"} <= {x.id for x in trusted.signals}
    assert trusted.trust_score > plain.trust_score and trusted.level == "trusted"


def test_missing_seller_profile(s):
    assert "seller_unknown" in ids(s, mk(s, seller=None))


# ---------------------------------------------------------------- history
def test_rating_jump(s):
    row = mk(s, seller="jump", rating=5.0, rating_count=180)
    assert "history_rating_jump" not in ids(s, row)
    s.add(SellerSnapshot(seller_id=row.seller_id, seen_at=utcnow() - timedelta(days=14), rating=4.0, rating_count=4))
    s.commit()
    sig = next(x for x in assess(s, row, Q, MARKET).signals if x.id == "history_rating_jump")
    assert "4 → 180" in sig.evidence and sig.source == "history"


def test_steady_growth_is_not_a_jump(s):
    row = mk(s, seller="steady", rating=4.9, rating_count=60)
    s.add(SellerSnapshot(seller_id=row.seller_id, seen_at=utcnow() - timedelta(days=20), rating=4.9, rating_count=52))
    s.commit()
    assert "history_rating_jump" not in ids(s, row)


def test_delete_and_repost_with_price_drop(s):
    h = ["1111222233334444", "5555666677778888", "9999aaaabbbbcccc"]
    old = mk(s, seller="relist", hashes=h, price=820, title="Asus TUF RTX 3090")
    snapshot_listing(s, old)
    old.removed_at = utcnow() - timedelta(days=2)
    s.add(old)
    s.commit()
    again = mk(s, seller="relist", hashes=h, price=560, title="Asus TUF RTX 3090")
    got = ids(s, again)
    assert got >= {"history_delete_repost", "price_drop_after_relist"}
    assert "history_reposted_new_seller" not in got and "image_reused_other_seller" not in got
    same_price = mk(s, seller="relist", hashes=h, price=810, title="Asus TUF RTX 3090")
    assert "price_drop_after_relist" not in ids(s, same_price)


def test_repost_under_new_account(s):
    h = ["abcdabcdabcdabcd", "1234123412341234", "f0f0f0f00f0f0f0f"]
    old = mk(s, seller="gone", hashes=h)
    old.posted_at = utcnow() - timedelta(days=12)
    old.removed_at = utcnow() - timedelta(days=3)
    s.add(old)
    s.commit()
    got = ids(s, mk(s, seller="fresh", hashes=h, joined=days_ago(1), rating_count=0))
    assert got >= {"history_reposted_new_seller", "image_reused_other_seller", "seller_new_account_high_value"}


def test_listing_velocity(s):
    row = mk(s, seller="fast")
    assert "history_listing_velocity" not in ids(s, row)
    for _ in range(8):
        mk(s, seller="fast", title="Random item", price=20)
    assert "history_listing_velocity" in ids(s, row)


def test_price_drop_within_a_listing_is_only_informational(s):
    row = mk(s, price=760)
    snapshot_listing(s, row)
    row.price = 720
    s.add(row)
    s.commit()
    sig = next(x for x in assess(s, row, Q, MARKET).signals if x.id == "price_dropped")
    assert sig.weight == 0 and "$760 → $720" in sig.evidence


# ---------------------------------------------------------------- validators + match score
def match(title: str, desc: str = GOOD_TEXT, q: StructuredQuery = Q, **kw):
    return evaluate_match(Listing(id="x:1", platform="x", native_id="1", title=title, description=desc, **kw), q)


def test_accessories_and_unrelated_items_are_not_matches():
    """Cases taken from a real OfferUp results page for "rtx 3090"."""
    for title in ["Heat killer Water block For DELL RTX 3090/3080", "8K HDMI Cable 10FT for RTX 3090 PS5 Xbox",
                  "Box Plus Accessories ONLY for NVIDIA EVGA RTX 3090", "Backplate for ASUS RTX 3090 Strix"]:
        m = match(title)
        assert m.score <= 15 and "not what you searched for" in m.hidden_reason, title
    for title in ["Intel NUC 11 Pro", "Nintendo Switch", "mid-tower ATX computer case NZXT H440"]:
        assert match(title).hidden_reason, title
    # real cards that merely mention a cooler, a box or "for" must stay
    for title in ["RTX 3090 AIO A water cooled", "EVGA RTX 3090 FTW3 Ultra Hybrid Graphics Card",
                  "RTX 3090 Founders with box, local pickup only", "RTX 3090 24GB great for 4K gaming"]:
        m = match(title)
        assert m.score == 100 and m.hidden_reason is None, title


def test_system_ram_in_the_description_is_not_a_vram_claim(s):
    pc = mk(s, title="Gaming PC with RTX 3090", desc="Ryzen 9, RTX 3090, 32GB RAM and a 16GB swap file. " + GOOD_TEXT)
    assert "item_spec_mismatch" not in ids(s, pc)


def test_many_units_does_not_count_the_listing_itself(s):
    one = mk(s, seller="solo", title="Gigabyte RTX 3090 Vision OC 24GB",
             other_titles=["Gigabyte RTX 3090 Vision OC 24GB", "RTX 3090 Founders Edition 24GB"])
    assert "seller_many_same_item" not in ids(s, one)  # two cards in total, and one of them is this listing


def test_gpu_near_misses_are_penalised():
    assert match("NVIDIA GeForce RTX 3090 Founders Edition 24GB").score == 100
    assert match("RTX 3090 Ti Founders Edition 24GB").score <= 45
    assert match("EVGA RTX 3080 FTW3 10GB").score <= 25
    assert match("RTX 3090 Founders BOX ONLY").score <= 5
    assert match("RTX 3090 for parts, no display").score <= 40
    assert match("3090 gpu", "works").score < 100
    assert match("RTX 3090 24GB").score > match("RTX 3090 12GB graphics card").score


LQ = StructuredQuery(keywords=["macbook", "pro", "m3", '14"', "18gb"], category_hint="laptop",
                     canonical_item='Apple MacBook Pro 14" M3 18GB')
CQ = StructuredQuery(keywords=["ps5", "disc", "edition"], category_hint="console",
                     canonical_item="Sony PlayStation 5 Disc Edition")


def test_laptop_and_console_near_misses():
    assert match('Apple MacBook Pro 14" M3 Pro 18GB 512GB', q=LQ).score >= 90
    assert match('MacBook Pro 14" M3 8GB 512GB', q=LQ).score <= 60
    assert match("MacBook Pro 14 M2 Pro 16GB", q=LQ).score <= 30
    assert match("MacBook Air 13 M3 16GB", q=LQ).score <= 35
    assert match('MacBook Pro 16" M3 Max 36GB', q=LQ).score <= 50
    assert match("Sony PlayStation 5 Disc Edition Console", q=CQ).score >= 90
    assert match("PlayStation 5 Digital Edition 825GB", q=CQ).score <= 40
    assert match("Xbox Series X 1TB", q=CQ).score <= 15
    assert "no controller included" in match("PS5 disc console only, no controller", q=CQ).notes


ITEM_CASES = [
    (Q, "RTX 3090 24GB", "Ran in my mining rig for 8 months.", "item_mining", True),
    (Q, "RTX 3090 24GB", "Never mined on, gaming only.", "item_mining", False),
    (Q, "RTX 3090 24GB", "Repasted and new thermal pads last month.", "item_reworked", True),
    (Q, "RTX 3090 24GB", "Starts artifacting after ten minutes.", "item_defect", True),
    (Q, "RTX 3090 24GB", "No artifacting, no issues at all.", "item_defect", False),
    (Q, "RTX 3090 12GB graphics card", GOOD_TEXT, "item_spec_mismatch", True),
    (Q, "RTX 3090 24GB graphics card", GOOD_TEXT, "item_spec_mismatch", False),
    (Q, "RTX 3090 BOX ONLY", "Empty box, no card included.", "item_box_only", True),
    (Q, "RTX 3090 with original box", GOOD_TEXT, "item_box_only", False),
    (Q, "RTX 3090 for parts", "Not working.", "item_for_parts", True),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "iCloud locked, I do not have the password.", "item_activation_lock", True),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "Signed out of iCloud, Find My is off.", "item_activation_lock", False),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "It is locked, forgot the password.", "item_locked", True),
    (LQ, "MacBook Pro 14 M3 Pro 18GB unlocked", "Factory reset.", "item_locked", False),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "MDM enrolled from my old job.", "item_mdm", True),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "There is an easy bypass.", "item_bypass", True),
    (LQ, "MacBook Pro 14 M3 Pro 18GB", "This macbook has 8GB memory.", "item_spec_mismatch", True),
    (CQ, "PS5 Disc Edition", "Console is banned from PSN.", "item_banned", True),
    (CQ, "PS5 Disc Edition", "Never banned, signs in fine.", "item_banned", False),
]


@pytest.mark.parametrize("q,title,desc,signal,fires", ITEM_CASES,
                         ids=[f"{c[3]}-{c[4]}-{i}" for i, c in enumerate(ITEM_CASES)])
def test_item_signals(s, q, title, desc, signal, fires):
    assert (signal in ids(s, mk(s, title=title, desc=desc), q=q)) is fires


def test_hard_excludes_understand_negation_and_synonyms():
    q = Q.model_copy(update=dict(exclude=["mining"], max_price=700, condition=["used"]))

    def why(title, desc=GOOD_TEXT, **kw):
        return hidden_reason(Listing(id="x:1", platform="x", native_id="1", title=title, description=desc, **kw), q)

    assert "mining" in (why("RTX 3090", "pulled from my mining rig") or "")
    assert "mining" in (why("RTX 3090", "was used for ETH for a year") or "")
    assert why("RTX 3090", "Never mined on, gaming only.") is None
    assert "over your $700" in (why("RTX 3090", price=735) or "")
    assert why("RTX 3090", condition="parts") == "condition is parts"
    assert why("RTX 3090", price=650, condition="used") is None


# ---------------------------------------------------------------- score computation
def review(adjustment=0, summary="Looks fine.", inconsistencies=()):
    return LlmReview(summary=summary, adjustment=adjustment, inconsistencies=list(inconsistencies),
                     photo_shows_item=None, photo_concerns=[], photo_confidence=0)


def test_score_is_base_minus_weights(s):
    w = load_weights()
    report = assess(s, mk(s, desc=GOOD_TEXT + " Must go today!"), Q, None)
    assert [x.id for x in report.signals] == ["script_urgency"]
    assert report.trust_score == w.base - w.signals["script_urgency"].weight


def test_critical_signal_caps_score_even_with_reassurance_and_llm(s):
    row = mk(s, platform="ebay", seller="top", joined=days_ago(3000), feedback_pct=99.9, rating_count=9000,
             badges=["Top Rated Seller"], desc=GOOD_TEXT + " I only take Steam gift cards.")
    report = assess(s, row, Q, MARKET, review=review(adjustment=10, summary="Totally safe, trust it."))
    assert report.trust_score <= 25 and report.level == "high_risk"
    assert report.hard_flags == ["Asks for gift cards"]


def test_llm_adjustment_is_clamped(s):
    base = assess(s, mk(s), Q, None).trust_score
    assert assess(s, mk(s), Q, None, review=review(adjustment=999)).trust_score == min(100, base + 10)
    down = assess(s, mk(s), Q, None, review=review(adjustment=-999))
    assert down.trust_score == base - 10 and down.llm_adjustment == -10 and down.llm_summary == "Looks fine."


def test_llm_inconsistency_needs_a_real_quote(s):
    row = mk(s, desc=GOOD_TEXT)
    fake = review(inconsistencies=[Inconsistency(problem="says it is broken", quote="this card is totally broken")])
    assert "llm_inconsistency" not in ids(s, row, review=fake)  # quote is not in the listing: dropped
    real = review(inconsistencies=[Inconsistency(problem="odd claim", quote="used only for gaming")])
    sig = next(x for x in assess(s, row, Q, MARKET, review=real).signals if x.id == "llm_inconsistency")
    assert sig.source == "llm" and "used only for gaming" in sig.evidence


def test_weights_file_is_tunable(s, tmp_path):
    custom = tmp_path / "weights.yaml"
    custom.write_text(WEIGHTS_PATH.read_text(encoding="utf-8").replace(
        "script_urgency:              {family: text, severity: low, weight: 6}",
        "script_urgency:              {family: text, severity: low, weight: 30}"), encoding="utf-8")
    row = mk(s, desc=GOOD_TEXT + " Must go today!")
    default, tuned = assess(s, row, Q, None), assess(s, row, Q, None, w=load_weights(custom))
    assert default.trust_score - tuned.trust_score == 24


def test_every_signal_id_used_in_code_is_in_weights_yaml():
    src = Path(market_mod.__file__).parent
    used = set()
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'(?:ctx\.add|v\.flag)\(\s*"([a-z_]+)"', text))
        used |= set(re.findall(r'flags\.append\(\(\s*"([a-z_]+)"', text))
        if path.name == "text.py":
            used |= set(re.findall(r'^    \("([a-z_]+)", "', text, re.M))  # the PATTERNS table
    known = set(load_weights().signals)
    assert used and used <= known, used - known
    assert known - used == set(), f"weights.yaml has ids no code emits: {known - used}"


# ---------------------------------------------------------------- market
def test_market_stats_drop_outliers_and_need_a_sample():
    median, p25, p75, kept = market_mod.compute_stats([700, 720, 735, 749, 765, 780, 45, 2400])
    assert 45 not in kept and 2400 not in kept and 700 <= p25 <= median <= p75 <= 780
    assert market_mod.compute_stats([700, 720, 740]) is None
    assert market_mod.compute_stats([]) is None


async def test_market_excludes_parts_box_and_wrong_models(session):
    m = await market_mod.get_market(session, Q)
    # mock eBay has a $45 box, a $240 parts card, a 3080, a 3090 Ti and a stock-photo scam at $350
    assert m and m.source.startswith("eBay active listings") and 700 <= m.median <= 780 and m.n >= 6
    assert 45 not in m.prices and 240 not in m.prices and 380 not in m.prices and 950 not in m.prices
    again = await market_mod.get_market(session, Q)
    assert again and again.updated_at == m.updated_at  # served from the 6h cache
