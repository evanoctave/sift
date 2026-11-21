"""Game console parsing and listing validation."""

import re
from dataclasses import dataclass

from sift.risk.textutil import first
from sift.risk.validators.generic import Verdict

FAMILIES: list[tuple[str, re.Pattern[str]]] = [
    ("Sony PlayStation 5", re.compile(r"\b(ps\s*5|playstation\s*5)\b", re.I)),
    ("Sony PlayStation 4", re.compile(r"\b(ps\s*4|playstation\s*4)\b", re.I)),
    ("Microsoft Xbox Series X", re.compile(r"\bxbox\s*series\s*x\b", re.I)),
    ("Microsoft Xbox Series S", re.compile(r"\bxbox\s*series\s*s\b", re.I)),
    ("Nintendo Switch 2", re.compile(r"\bswitch\s*2\b", re.I)),
    ("Nintendo Switch", re.compile(r"\b(nintendo\s*)?switch\b", re.I)),
]
DIGITAL_RE = re.compile(r"\bdigital\b|\bdiscless\b|\bno\s+dis[ck]\s+drive\b", re.I)
DISC_RE = re.compile(r"\bdis[ck]\b|\bblu-?ray\b", re.I)


@dataclass(frozen=True)
class ConsoleSpec:
    family: str
    edition: str | None  # "disc" | "digital" | None when not stated

    @property
    def canonical(self) -> str:
        return f"{self.family} {self.edition.title()} Edition" if self.edition else self.family


def parse(text: str) -> ConsoleSpec | None:
    for family, pattern in FAMILIES:
        if pattern.search(text):
            edition = "digital" if DIGITAL_RE.search(text) else "disc" if DISC_RE.search(text) else None
            return ConsoleSpec(family, edition if "PlayStation" in family else None)
    return None


BANNED = r"\bbanned\b|\bconsole\s+ban\b|\bpsn\s+ban\b|\bwon'?t\s+connect\s+online\b|\bcan(?:'?t|not)\s+(?:go|get|play)\s+online\b" \
         r"|\boffline\s+only\b"
NO_CONTROLLER = r"\bno\s+controllers?\b|\bconsole\s+only\b|\bwithout\s+(?:a\s+)?controller\b|\bcontroller\s+not\s+included\b"


def validate(query_text: str, title: str, description: str) -> Verdict:
    v = Verdict()
    text = f"{title}\n{description}"
    want, got = parse(query_text), parse(title) or parse(text)
    if want and got:
        if want.family != got.family:
            v.limit(15, f"this is a {got.family}, not a {want.family}")
        elif want.edition and (edition := got.edition or (parse(text) or got).edition) and edition != want.edition:
            v.limit(40, f"{edition} edition, you asked for {want.edition}")
    if (ev := first(BANNED, text)) is not None:
        v.flag("item_banned", "Console is banned / cannot go online", ev)
        v.limit(35, "banned from online play")
    if first(NO_CONTROLLER, text, negatable=False) is not None:
        v.delta -= 8
        v.notes.append("no controller included")
    return v
