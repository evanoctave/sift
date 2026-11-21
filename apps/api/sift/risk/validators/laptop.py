"""Laptop (mostly MacBook) spec parsing and listing validation."""

import re
from dataclasses import dataclass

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
