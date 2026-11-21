"""Phrase finding that returns evidence and understands simple negation ("never mined on")."""

import re

NEGATORS = {"no", "not", "never", "non", "isn't", "isnt", "wasn't", "wasnt", "without", "zero", "n't", "aren't",
            "arent", "doesn't", "doesnt", "don't", "dont", "nor"}
# Listing-speak for an exclusion term: what the buyer types -> what sellers actually write.
SYNONYMS: dict[str, str] = {
    "mining": r"\bmin(?:ing|ed|er|ers)\b|\beth(?:ereum)?\b|\bcrypto\b",
    "parts": r"\bfor\s+parts\b|\bparts\s+only\b|\bnot\s+working\b|\bas[- ]is\b|\bbroken\b|\bparts\s*/\s*repair\b",
    "broken": r"\bbroken\b|\bnot\s+working\b|\bcracked\b|\bdead\b|\bfor\s+parts\b",
    "box": r"\bbox\s+only\b|\bempty\s+box\b",
    "box only": r"\bbox\s+only\b|\bempty\s+box\b",
    "locked": r"\blocked\b|\bicloud\b|\bactivation\s+lock\b",
    "icloud locked": r"\bicloud\s+lock(?:ed)?\b|\bactivation\s+lock\b",
    "digital": r"\bdigital\b|\bdiscless\b",
    "refurbished": r"\brefurb(?:ished)?\b|\brenewed\b",
}


def snippet(text: str, start: int, end: int, pad: int = 28) -> str:
    a, b = max(0, start - pad), min(len(text), end + pad)
    while a > 0 and not text[a - 1].isspace():  # widen to whole words so quotes never start mid-word
        a -= 1
    while b < len(text) and not text[b].isspace():
        b += 1
    return ("…" if a else "") + " ".join(text[a:b].split()) + ("…" if b < len(text) else "")


def negated(text: str, start: int) -> bool:
    """True if one of the three words before `start` (same clause) is a negator."""
    before = re.split(r"[.!?;,\n]", text[:start])[-1].lower()
    return any(w in NEGATORS or w.endswith("n't") for w in re.findall(r"[a-z']+", before)[-3:])


def hits(pattern: str | re.Pattern[str], text: str, negatable: bool = True) -> list[str]:
    """Evidence snippets for every match of `pattern`; negated matches are skipped when negatable."""
    rx = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
    return [snippet(text, m.start(), m.end()) for m in rx.finditer(text)
            if not (negatable and negated(text, m.start()))]


def first(pattern: str | re.Pattern[str], text: str, negatable: bool = True) -> str | None:
    found = hits(pattern, text, negatable)
    return found[0] if found else None


def exclusion_hit(term: str, text: str) -> str | None:
    """Does this listing mention something the buyer excluded? Returns the evidence."""
    pattern = SYNONYMS.get(term.lower()) or rf"\b{re.escape(term.lower())}(?:s|es)?\b"
    return first(pattern, text)
