"""GPU model parsing and listing validation."""

import re
from dataclasses import dataclass

from sift.risk.textutil import first
from sift.risk.validators.generic import Verdict

# Valid VRAM sizes (GB) per model. A listing claiming anything else is wrong or lying.
VRAM: dict[str, set[int]] = {
    "3050": {6, 8}, "3060": {8, 12}, "3060 ti": {8}, "3070": {8}, "3070 ti": {8}, "3080": {10, 12},
    "3080 ti": {12}, "3090": {24}, "3090 ti": {24},
    "4060": {8}, "4060 ti": {8, 16}, "4070": {12}, "4070 super": {12}, "4070 ti": {12},
    "4070 ti super": {16}, "4080": {16}, "4080 super": {16}, "4090": {24},
    "5060": {8}, "5060 ti": {8, 16}, "5070": {12}, "5070 ti": {16}, "5080": {16}, "5090": {32},
}
MODEL_RE = re.compile(
    r"\b(?:(rtx|gtx|rx)\s*-?\s*)?(\d{4})\s*-?\s*(ti\s*super|ti|super|xtx|xt)?(?![\w.])", re.I)
VRAM_RE = re.compile(r"\b(\d{1,2})\s*g[bB]?\b(?!\s*(?:ram|ssd|ddr))", re.I)


@dataclass(frozen=True)
class GpuSpec:
    brand: str  # "nvidia" | "amd"
    model: str  # "3090"
    suffix: str | None  # "ti", "super", "ti super", "xt", "xtx"
    vram: int | None  # as stated in the text, if stated

    @property
    def key(self) -> str:
        return f"{self.model} {self.suffix}" if self.suffix else self.model

    @property
    def canonical(self) -> str:
        if self.brand == "amd":
            return f"AMD Radeon RX {self.key.upper()}"
        sizes = VRAM.get(self.key, set())
        vram = f" {next(iter(sizes))}GB" if len(sizes) == 1 else (f" {self.vram}GB" if self.vram else "")
        return f"NVIDIA GeForce RTX {self.model}{' ' + self.suffix.title() if self.suffix else ''}{vram}"


def parse(text: str) -> GpuSpec | None:
    for m in MODEL_RE.finditer(text):
        prefix, model = (m.group(1) or "").lower(), m.group(2)
        suffix = re.sub(r"\s+", " ", m.group(3).lower()) if m.group(3) else None
        if prefix == "rx":
            brand = "amd"
        elif model in VRAM or prefix in ("rtx", "gtx"):
            brand = "nvidia"
        else:
            continue  # a bare 4-digit number that is not a known card ("2023", "1200")
        v = VRAM_RE.search(text)
        return GpuSpec(brand, model, suffix, int(v.group(1)) if v else None)
    return None


MINING = r"\bmin(?:ing|ed|er)\b|\beth(?:ereum)?\b|\bcrypto\b|\bhash\s*rate\b"
REWORKED = r"\breflow(?:ed)?\b|\bre-?past(?:e|ed)\b|\bnew\s+thermal\s+pads\b|\breball(?:ed)?\b|\bre-?padded\b"
DEFECT = r"\bartifact(?:s|ing)?\b|\bno\s+display\b|\bblack\s+screen\b|\boverheat(?:s|ing)?\b|\bcrash(?:es|ing)\b" \
         r"|\bnot\s+detected\b|\bcoil\s+whine\b|\bfan\s+(?:rattle|broken|dead)\b"


def validate(query_text: str, title: str, description: str) -> Verdict:
    v = Verdict()
    text = f"{title}\n{description}"
    want, got = parse(query_text), parse(title) or parse(description)
    if want and got:
        if got.model != want.model or got.brand != want.brand:
            v.limit(25, f"this is a {got.key.upper()}, not a {want.key.upper()}")
        elif got.suffix != want.suffix:
            v.limit(45, f"this is a {got.key.title()}, not a {want.key.title()}")
    elif want and not got:
        v.limit(70, "model number not stated in the listing")
    titled = parse(title)  # the description may be talking about system RAM, so only trust the title
    if titled and titled.vram and titled.key in VRAM and titled.vram not in VRAM[titled.key]:
        got = titled
        real = "/".join(f"{x}GB" for x in sorted(VRAM[got.key]))
        v.flags.append(("item_spec_mismatch", "VRAM does not match the model",
                        f"an RTX {got.key.title()} has {real}; the listing says {got.vram}GB"))
        v.delta -= 15
        v.notes.append(f"claims {got.vram}GB VRAM, which this model never shipped with")
    if (ev := first(MINING, text)) is not None:
        v.flag("item_mining", "Mining use mentioned", ev)
    if (ev := first(REWORKED, text)) is not None:
        v.flag("item_reworked", "Card has been repasted / reworked", ev)
    if (ev := first(DEFECT, text)) is not None:
        v.flag("item_defect", "Described defect", ev)
        v.limit(55, "seller describes a defect")
    return v
