import pytest

from sift.query.regex_parser import parse

ALL = ["ebay", "offerup", "facebook"]

# (input, expected field values). Only the listed fields are checked.
CASES: list[tuple[str, dict]] = [
    # the three examples from the spec
    ("rtx 3090 under $700 within 30 miles, no mining cards",
     dict(keywords=["rtx", "3090"], max_price=700, radius_miles=30, exclude=["mining"],
          category_hint="gpu", canonical_item="NVIDIA GeForce RTX 3090 24GB")),
    ('macbook pro m3 14" 18gb under 1200 local pickup only',
     dict(max_price=1200, pickup_only=True, category_hint="laptop", canonical_item='Apple MacBook Pro 14" M3 18GB')),
    ("ps5 disc edition under $300, sealed",
     dict(max_price=300, condition=["new"], category_hint="console",
          canonical_item="Sony PlayStation 5 Disc Edition", keywords=["ps5", "disc", "edition"])),
    # price forms
    ("3090 <700", dict(max_price=700, keywords=["3090"])),
    ("3090 < $700", dict(max_price=700)),
    ("rtx 3090 700 max", dict(max_price=700, keywords=["rtx", "3090"])),
    ("rtx 3090 max 700", dict(max_price=700)),
    ("rtx 4090 between 500-700", dict(min_price=500, max_price=700, keywords=["rtx", "4090"])),
    ("rtx 4090 between $1,200 and $1,500", dict(min_price=1200, max_price=1500)),
    ("gaming laptop $800-$1200", dict(min_price=800, max_price=1200, keywords=["gaming", "laptop"])),
    ("macbook air under 1.2k", dict(max_price=1200)),
    ("iphone 15 pro over 400 under 650", dict(min_price=400, max_price=650, keywords=["iphone", "15", "pro"])),
    ("herman miller aeron up to $350", dict(max_price=350, keywords=["herman", "miller", "aeron"])),
    ("steam deck oled $450 or less", dict(max_price=450, keywords=["steam", "deck", "oled"])),
    ("canon r6 at least 900", dict(min_price=900)),
    ("road bike budget 500", dict(max_price=500, keywords=["road", "bike"])),
    ("rtx 3080 no more than 400 bucks", dict(max_price=400, keywords=["rtx", "3080"])),
    ("switch oled", dict(min_price=None, max_price=None, canonical_item="Nintendo Switch")),
    # radius and location
    ("ps5 within 15 mi", dict(radius_miles=15, keywords=["ps5"])),
    ("ps5 10 miles", dict(radius_miles=10)),
    ("ps5 near Anaheim, CA under 300", dict(location="Anaheim, CA", max_price=300, keywords=["ps5"])),
    ("couch in long beach under 200", dict(location="Long Beach", max_price=200, keywords=["couch"])),
    ("ps5 near 92831", dict(location="92831")),
    ("ps5 in good condition", dict(location="Fullerton, CA")),  # "in good" is not a place
    ("xbox series x", dict(location="Fullerton, CA", radius_miles=30)),  # defaults
    # exclusions
    ("rtx 3090 not for parts", dict(exclude=["parts"], condition=None)),
    ("rtx 3090 without box, no mining", dict(exclude=["box", "mining"])),
    ("rtx 3090 no mining or broken ones", dict(exclude=["mining", "broken"])),
    ("ps5 -digital under 350", dict(exclude=["digital"], max_price=350)),
    ("macbook pro m3 no icloud locked, no mdm", dict(exclude=["icloud locked", "mdm"])),
    ("ps5 no shipping", dict(pickup_only=True, exclude=[])),
    # condition
    ("used rtx 3090", dict(condition=["used"], keywords=["rtx", "3090"])),
    ("rtx 3090 brand new", dict(condition=["new"])),
    ("macbook pro refurbished or used", dict(condition=["used", "refurb"])),
    ("ps5 like new", dict(condition=["used"])),
    ("rtx 3090 for parts", dict(condition=["parts"], exclude=[])),
    # platforms
    ("rtx 3090 on ebay", dict(platforms=["ebay"], keywords=["rtx", "3090"])),
    ("rtx 3090 offerup and facebook only", dict(platforms=["offerup", "facebook"])),
    ("rtx 3090 no ebay", dict(platforms=["offerup", "facebook"], exclude=[])),
    ("rtx 3090 fb marketplace", dict(platforms=["facebook"])),
    ("rtx 3090", dict(platforms=ALL)),
    # shipping, must-include, mess
    ("rtx 3090 shipping ok", dict(shipping_ok=True)),
    ('rtx 3090 "founders edition" under 700', dict(must_include=["founders edition"], max_price=700)),
    ("  RTX   3090 ,, UNDER $700!!  ", dict(max_price=700, keywords=["rtx", "3090"])),
    ("looking for a cheap rtx 3090 ti please", dict(keywords=["rtx", "3090", "ti"],
                                                    canonical_item="NVIDIA GeForce RTX 3090 Ti 24GB")),
    ("i want an RTX3090 under 650 within 25 miles local pickup only no mining no ebay",
     dict(keywords=["rtx3090"], max_price=650, radius_miles=25, pickup_only=True, exclude=["mining"],
          platforms=["offerup", "facebook"], canonical_item="NVIDIA GeForce RTX 3090 24GB")),
    ("playstation 5 digital under 250", dict(canonical_item="Sony PlayStation 5 Digital Edition")),
    ("macbook air m2 13 inch 16gb 512gb", dict(canonical_item='Apple MacBook Air 13" M2 16GB')),
    ("rx 7900 xt under 500", dict(canonical_item="AMD Radeon RX 7900 XT", category_hint="gpu")),
    ("", dict(keywords=[], max_price=None)),
]


@pytest.mark.parametrize("text,expected", CASES, ids=[c[0][:45] or "empty" for c in CASES])
def test_parse(text: str, expected: dict) -> None:
    q = parse(text, default_location="Fullerton, CA", default_radius=30)
    got = {k: getattr(q, k) for k in expected}
    assert got == expected


def test_case_count() -> None:
    assert len(CASES) >= 30
