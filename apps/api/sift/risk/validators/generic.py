"""Checks that apply to any item, plus the Verdict type every validator returns."""

from dataclasses import dataclass, field

from sift.risk.textutil import first

BOX_ONLY = r"\bbox\s+only\b|\bempty\s+(?:retail\s+)?box\b|\bno\s+(?:card|gpu|console|laptop|item|unit|phone)\s+included\b" \
           r"|\bjust\s+the\s+box\b"
FOR_PARTS = r"\bfor\s+parts\b|\bparts\s+only\b|\bparts\s*(?:/|or)\s*repair\b|\bnot\s+working\b|\bdoes(?:n'?t|\s+not)\s+work\b" \
            r"|\bwon'?t\s+(?:turn\s+on|boot|power)\b|\bdead\b"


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


def validate(query_text: str, title: str, description: str, v: Verdict | None = None) -> Verdict:
    v = v or Verdict()
    text = f"{title}\n{description}"
    if (ev := first(BOX_ONLY, text, negatable=False)) is not None:
        v.flag("item_box_only", "Box only: the item itself is not included", ev)
        v.limit(5, "box only, no item")
    if (ev := first(FOR_PARTS, text, negatable=False)) is not None:
        v.flag("item_for_parts", "Sold for parts / not working", ev)
        v.limit(40, "for parts or not working")
    return v
