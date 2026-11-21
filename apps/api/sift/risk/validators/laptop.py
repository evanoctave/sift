"""Laptop (mostly MacBook) spec parsing and listing validation."""

import re
from dataclasses import dataclass

from sift.risk.textutil import first
from sift.risk.validators.generic import Verdict

LAPTOP_RE = re.compile(r"\b(macbook|laptop|notebook|thinkpad|chromebook|zenbook|ultrabook)\b", re.I)
MAC_RE = re.compile(r"\bmacbook\s*(pro|air)?\b", re.I)
CHIP_RE = re.compile(r"\bm([1-5])\s*(pro|max|ultra)?\b", re.I)
SIZE_RE = re.compile(r"(?<![\d.])(13|14|15|16)(?:\.\d)?\s*(?:\"|”|''|-?\s*inch(?:es)?\b|-?\s*in\b)"
                     r"|\bmacbook\s*(?:pro|air)\s*(13|14|15|16)\b"
                     r"|\b(?:m[1-5](?:\s*(?:pro|max))?)\s+(13|14|15|16)\b(?!\s*gb)", re.I)
GB_RE = re.compile(r"\b(\d{1,4})\s*(gb|tb)\b", re.I)
RAM_SIZES = {8, 16, 18, 24, 32, 36, 48, 64, 96, 128}


@dataclass(frozen=True)
class LaptopSpec:
    family: str | None  # "MacBook Pro" | "MacBook Air" | None for other laptops
    gen: int | None  # Apple silicon generation: 3 for M3
    tier: str | None  # "pro" | "max" | "ultra" | None (base chip, or not stated)
    size: int | None
    ram: int | None
    storage: int | None  # GB

    @property
    def canonical(self) -> str | None:
        if not self.family:
            return None
        parts = ["Apple", self.family]
        if self.size:
            parts.append(f'{self.size}"')
        if self.gen:
            parts.append(f"M{self.gen}" + (f" {self.tier.title()}" if self.tier else ""))
        if self.ram:
            parts.append(f"{self.ram}GB")
        return " ".join(parts)


def parse(text: str) -> LaptopSpec | None:
    if not LAPTOP_RE.search(text):
        return None
    mac, chip, size = MAC_RE.search(text), CHIP_RE.search(text), SIZE_RE.search(text)
    ram = storage = None
    for m in GB_RE.finditer(text):
        n = int(m.group(1)) * (1024 if m.group(2).lower() == "tb" else 1)
        if n in RAM_SIZES and ram is None:
            ram = n
        elif n >= 128 and storage is None:
            storage = n
    return LaptopSpec(
        family=f"MacBook {(mac.group(1) or 'Pro').title()}" if mac else None,
        gen=int(chip.group(1)) if chip else None,
        tier=chip.group(2).lower() if chip and chip.group(2) else None,
        size=int(next(g for g in size.groups() if g)) if size else None,
        ram=ram, storage=storage)


ACTIVATION = r"\bicloud\s+lock(?:ed)?\b|\bactivation\s+lock(?:ed)?\b(?!\s+(?:is\s+)?(?:off|removed|disabled))" \
             r"|\bfind\s+my\b[^.\n]{0,12}\b(?:is\s+)?(?:still\s+)?on\b"
LOCKED = r"(?<!un)\blocked\b|\bforgot\s+(?:the\s+|my\s+)?(?:password|passcode|apple\s+id|pin)\b|\bfirmware\s+(?:lock|password)\b" \
         r"|\befi\s+lock\b|\bdon'?t\s+(?:have|know)\s+the\s+password\b"
MDM = r"\bmdm\b|\bremote\s+management\b|\bdevice\s+enrol+ment\b|\bsupervised\b|\bcompany\s+(?:managed|owned)\b"
BYPASS = r"\bbypass(?:ed|able)?\b|\bjailbr(?:eak|oken)\b|\bcan\s+be\s+unlocked\b|\bunlock\s+it\b"


def validate(query_text: str, title: str, description: str) -> Verdict:
    v = Verdict()
    text = f"{title}\n{description}"
    want, got = parse(query_text), parse(title)
    if want and got:
        if want.family and got.family and want.family != got.family:
            v.limit(35, f"this is a {got.family}, not a {want.family}")
        if want.gen and got.gen and want.gen != got.gen:
            v.limit(30, f"M{got.gen} chip, you asked for M{want.gen}")
        if want.tier and got.gen == want.gen and got.tier != want.tier:
            v.limit(55, f"M{got.gen} {got.tier or 'base'} chip, you asked for {want.tier.title()}")
        if want.size and got.size and want.size != got.size:
            v.limit(50, f'{got.size}" screen, you asked for {want.size}"')
        if want.ram and got.ram and want.ram != got.ram:
            v.limit(60, f"{got.ram}GB memory, you asked for {want.ram}GB")
    inside = parse(f"macbook {description}") if got and got.family else None
    if got and inside:
        for label, a, b in (("memory", got.ram, inside.ram), ("chip generation", got.gen, inside.gen)):
            if a and b and a != b:
                v.flags.append(("item_spec_mismatch", "Title and description disagree",
                                f"{label}: the title says {a}, the description says {b}"))
    activation = first(ACTIVATION, text)
    if activation is not None:
        v.flag("item_activation_lock", "Activation / iCloud locked", activation)
        v.limit(20, "activation locked: cannot be set up by a new owner")
    elif (ev := first(LOCKED, text)) is not None:
        v.flag("item_locked", "Device is locked", ev)
        v.limit(30, "locked device")
    if (ev := first(MDM, text)) is not None:
        v.flag("item_mdm", "Managed by an organisation (MDM)", ev)
        v.limit(35, "MDM enrolled: someone else controls the device")
    if (ev := first(BYPASS, text)) is not None:
        v.flag("item_bypass", "Mentions a lock bypass", ev)
    return v
