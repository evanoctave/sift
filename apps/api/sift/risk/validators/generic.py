"""Checks that apply to any item, plus the Verdict type every validator returns."""

import re
from dataclasses import dataclass, field

from sift.risk.textutil import first

BOX_ONLY = r"\bbox\s+only\b|\b(?:box|accessories|packaging)(?:\s+(?:plus|and|&|with)\s+\w+){0,2}\s+only\b|\bempty\s+(?:retail\s+)?box\b|\bno\s+(?:card|gpu|console|laptop|item|unit|phone)\s+included\b" \
           r"|\bjust\s+the\s+box\b"
FOR_PARTS = r"\bfor\s+parts\b|\bparts\s+only\b|\bparts\s*(?:/|or)\s*repair\b|\bnot\s+working\b|\bdoes(?:n'?t|\s+not)\s+work\b" \
            r"|\bwon'?t\s+(?:turn\s+on|boot|power)\b|\bdead\b"


FOR_RE = re.compile(r"\b(?:for|fits|compatible\s+with)\b", re.I)
ACCESSORY_RE = re.compile(
    r"\b(?:water\s*block|waterblock|back\s*plate|bracket|cable|cord|adapter|riser|shroud|heat\s*sink|cooler|"
    r"thermal\s+pads?|fans?|box|manual|sticker|decal|case|sleeve|stand|skin|cover|charger|dock|mount|strap|"
    r"screen\s+protector|keyboard|battery|replacement|parts?|accessor(?:y|ies)|faceplates?|plates?)\b", re.I)
GENERIC_WORDS = {"nvidia", "geforce", "apple", "sony", "edition", "the", "and", "with", "new", "amd", "radeon"}


@dataclass
class Verdict:
    cap: int = 100  # ceiling for the match score
    delta: int = 0  # added to the fuzzy score before the cap
    notes: list[str] = field(default_factory=list)  # why the match score is what it is
    flags: list[tuple[str, str, str]] = field(default_factory=list)  # (signal id, title, evidence)

    def limit(self, cap: int, note: str) -> None:
        self.cap = min(self.cap, cap)
        self.notes.append(note)

    def flag(self, signal_id: str, title: str, evidence: str) -> None:
        self.flags.append((signal_id, title, f"“{evidence}”"))


def accessory_for(query_text: str, title: str) -> str | None:
    """'Water block for RTX 3090', 'HDMI cable for PS5': an add-on that names the item, not the item."""
    m = FOR_RE.search(title)
    if not m:
        return None
    before, after = title[: m.start()], title[m.end():].lower()
    part = ACCESSORY_RE.search(before)
    wanted = [w for w in re.findall(r"[a-z0-9]+", query_text.lower()) if len(w) >= 3 and w not in GENERIC_WORDS]
    return part.group(0) if part and any(w in after for w in wanted) else None


def validate(query_text: str, title: str, description: str, v: Verdict | None = None) -> Verdict:
    v = v or Verdict()
    text = f"{title}\n{description}"
    if (part := accessory_for(query_text, title)) is not None:
        v.limit(15, f"an accessory ({part.lower()}) for the item, not the item itself")
    if (ev := first(BOX_ONLY, text, negatable=False)) is not None:
        v.flag("item_box_only", "Box only: the item itself is not included", ev)
        v.limit(5, "box only, no item")
    if (ev := first(FOR_PARTS, text, negatable=False)) is not None:
        v.flag("item_for_parts", "Sold for parts / not working", ev)
        v.limit(40, "for parts or not working")
    return v
