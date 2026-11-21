"""Deterministic query parser. Always available; also the fallback when the LLM parser fails.

Works by repeatedly matching a pattern, recording what it means and blanking the matched span,
so whatever text is left at the end is the item itself.
"""

import re
from collections.abc import Callable

from sift.query.schema import PLATFORMS, Condition, StructuredQuery
from sift.risk.validators import detect

NUM = r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?"
PLATFORM_WORDS = {"ebay": "ebay", "offerup": "offerup", "offer up": "offerup", "facebook marketplace": "facebook",
                  "fb marketplace": "facebook", "facebook": "facebook", "marketplace": "facebook", "fb": "facebook"}
PLATFORM_ALT = "|".join(sorted(map(re.escape, PLATFORM_WORDS), key=len, reverse=True))
STOP = {"a", "an", "the", "for", "with", "and", "or", "only", "i", "im", "want", "wanted", "looking", "need",
        "find", "me", "please", "price", "priced", "dollars", "bucks", "usd", "local", "pickup", "pick", "up",
        "shipping", "shipped", "on", "in", "any", "good", "deal", "deals", "cheap", "some", "to", "of", "my",
        "that", "is", "are", "it", "one", "at", "from", "must", "be", "condition", "buy", "search", "get"}
EXCLUDE_FILLER = {"card", "cards", "ones", "one", "listings", "listing", "items", "item", "units", "unit",
                  "any", "a", "the", "stuff", "sellers", "seller", "please", "junk"}
NOT_A_PLACE = {"a", "an", "the", "good", "great", "box", "stock", "new", "excellent", "mint", "working", "perfect",
               "original", "hand", "person", "store", "any", "my", "like", "used", "sealed", "bulk", "total"}


def _num(m: re.Match[str], i: int = 1) -> float:
    v = float(m.group(i).replace(",", ""))
    return v * 1000 if m.group(i + 1) else v


def parse(text: str, default_location: str | None = None, default_radius: int | None = None) -> StructuredQuery:
    q = StructuredQuery()
    rest = " " + re.sub(r"[“”]", '"', text.strip()) + " "

    def take(pattern: str, fn: Callable[[re.Match[str]], None], flags: int = re.I) -> None:
        nonlocal rest
        for m in list(re.finditer(pattern, rest, flags)):
            fn(m)
        rest = re.sub(pattern, " ", rest, flags=flags)

    # --- must-include: quoted phrases
    take(r'"([^"]{2,40})"(?!\s*(?:m\d|\d))', lambda m: q.must_include.append(m.group(1).strip().lower())
         if not re.fullmatch(r"\d{2}", m.group(1).strip()) else None)

    # --- pickup / shipping
    def pickup(_: re.Match[str]) -> None:
        q.pickup_only = True

    def shipping(_: re.Match[str]) -> None:
        q.shipping_ok = True

    take(r"\b(?:local\s+)?pick\s*-?up\s+only\b|\blocal\s+only\b|\bno\s+shipping\b|\bin\s+person\s+only\b"
         r"|\blocal\s+pick\s*-?up\b|\bmeet\s*-?up\s+only\b", pickup)
    take(r"\bshipping\s+(?:is\s+)?(?:ok|okay|fine)\b|\bcan\s+ship\b|\bwill\s+ship\b|\bshipped\b|\bor\s+shipp?ed\b"
         r"|\bwith\s+shipping\b|\bships?\s+to\s+me\b", shipping)

    # --- platforms: "no ebay", "ebay only", "on offerup and facebook"
    banned: set[str] = set()
    named: list[str] = []
    take(rf"\b(?:no|not(?:\s+on)?|without|except|skip)\s+({PLATFORM_ALT})\b",
         lambda m: banned.add(PLATFORM_WORDS[m.group(1).lower()]))
    take(rf"\b(?:(?:only\s+)?(?:on|from|via|search)\s+)?({PLATFORM_ALT})(?:\s+only)?\b",
         lambda m: named.append(PLATFORM_WORDS[m.group(1).lower()]))
    chosen = [p for p in PLATFORMS if (not named or p in named) and p not in banned]
    q.platforms = chosen or list(PLATFORMS)

    # --- radius (before prices: "max 30 miles" is not a price)
    def radius(m: re.Match[str]) -> None:
        q.radius_miles = int(m.group(1))

    take(r"\b(?:within|inside|in\s+a|max(?:imum)?)?\s*(\d{1,3})\s*-?\s*(?:miles?|mi)\b(?:\s+(?:radius|away|of\s+me|from\s+me))?",
         radius)

    # --- prices
    def between(m: re.Match[str]) -> None:
        q.min_price, q.max_price = sorted((_num(m, 1), _num(m, 3)))

    def max_price(m: re.Match[str]) -> None:
        q.max_price = _num(m)

    def min_price(m: re.Match[str]) -> None:
        q.min_price = _num(m)

    take(rf"\b(?:between|from)\s*{NUM}\s*(?:-|–|to|and)\s*{NUM}", between)
    take(rf"\${NUM[3:]}\s*(?:-|–|to)\s*{NUM}", between)
    take(rf"(?:\b(?:under|below|less\s+than|cheaper\s+than|no\s+more\s+than|up\s+to|at\s+most|max(?:imum)?(?:\s+(?:of|price))?"
         rf"|budget(?:\s+(?:of|is))?)|<=?)\s*{NUM}", max_price)
    take(rf"{NUM}\s*(?:max\b|or\s+less\b|or\s+under\b|or\s+below\b|tops\b|budget\b)", max_price)
    take(rf"(?:\b(?:over|above|more\s+than|at\s+least|min(?:imum)?(?:\s+of)?)|>=?)\s*{NUM}", min_price)
    take(rf"{NUM}\s*(?:min\b|or\s+more\b|\+)", min_price)
    take(r"\b(?:dollars|bucks|usd|obo)\b", lambda m: None)

    # --- exclusions: "no mining cards", "not for parts", "without box", "-broken"
    def exclude(m: re.Match[str]) -> None:
        for part in re.split(r"\s+or\s+|\s*/\s*|\s+nor\s+", m.group(1).lower()):
            words = [w for w in re.findall(r"[a-z0-9']+", part) if w not in EXCLUDE_FILLER]
            term = " ".join(words).removeprefix("for ").strip()
            if term and term not in q.exclude:
                q.exclude.append(term)

    stop_at = r"(?=\s*(?:,|;|\.\s|$|\bno\b|\bnot\b|\bwithout\b|\band\b|\bbut\b|\bunder\b|\bwithin\b|\bmax\b|\$|<|>))"
    take(rf"(?:\bno\b|\bnot\b|\bwithout\b|\bexclud(?:e|ing)\b|\bavoid\b|\bskip\b|(?<=\s)-(?=[a-z]))\s*([a-z][^,;.$<>]*?){stop_at}",
         exclude)

    # --- location
    def location(m: re.Match[str]) -> None:
        place = m.group(1).strip(" ,")
        if place.split()[0].lower() not in NOT_A_PLACE:
            q.location = place if re.search(r"\d", place) else place.title().replace(", Ca", ", CA")

    take(r"\b(?:in|near|around|close\s+to)\s+((?:zip\s*)?\d{5}|[a-z][a-z.']*(?:\s+[a-z][a-z.']*){0,2}(?:,\s*[a-z]{2})?)"
         r"(?=\s*(?:,|$|\bfor\b))", location)
    if q.location and re.fullmatch(r"(?:zip\s*)?\d{5}", q.location, re.I):
        q.location = q.location[-5:]

    # --- condition
    conditions: list[Condition] = []

    def cond(value: Condition) -> Callable[[re.Match[str]], None]:
        def add(_: re.Match[str]) -> None:
            if value not in conditions:
                conditions.append(value)
        return add

    take(r"\blike\s+new\b|\bmint\b|\bused\b|\bpre-?owned\b|\bsecond\s*-?hand\b", cond("used"))
    take(r"\bbrand\s+new\b|\bsealed\b|\bunopened\b|\bbnib\b|\bnib\b|\bnew\b", cond("new"))
    take(r"\brefurb(?:ished)?\b|\brenewed\b|\bopen\s*-?box\b", cond("refurb"))
    take(r"\bfor\s+parts\b|\bparts\s+only\b|\bbroken\b|\bas-?is\b", cond("parts"))
    q.condition = conditions or None

    # --- what is left is the item
    q.keywords = [t for t in (w.strip(".,;:!?()[]") for w in rest.lower().split())
                  if t and t not in STOP and not re.fullmatch(r"[-–$<>=+]+", t)]
    q.category_hint, q.canonical_item = detect(" ".join(q.keywords))
    q.location = q.location or default_location
    q.radius_miles = q.radius_miles or default_radius
    return q
