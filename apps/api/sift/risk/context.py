"""Weights loading and the per-listing context every signal function receives."""

from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel
from sqlmodel import Session, select

from sift.api.schemas import MarketOut
from sift.config import PKG_DIR
from sift.db.models import Listing, ListingImage, Seller, utcnow
from sift.query.schema import StructuredQuery
from sift.risk.models import Family, Severity, Signal

WEIGHTS_PATH = PKG_DIR / "risk" / "weights.yaml"


class SignalSpec(BaseModel):
    family: Family
    severity: Severity
    weight: float


class Weights(BaseModel):
    base: float
    caps: dict[str, float]
    levels: dict[str, float]
    llm_max_adjust: int
    thresholds: dict[str, float]
    signals: dict[str, SignalSpec]


@lru_cache(maxsize=2)
def _load(path: Path, mtime: float) -> Weights:
    return Weights.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_weights(path: Path = WEIGHTS_PATH) -> Weights:
    return _load(path, path.stat().st_mtime)  # re-read whenever the file is edited


@dataclass
class Ctx:
    s: Session
    listing: Listing
    q: StructuredQuery
    w: Weights
    market: MarketOut | None = None
    seller: Seller | None = None
    images: list[ListingImage] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)

    @classmethod
    def build(cls, s: Session, listing: Listing, q: StructuredQuery, market: MarketOut | None,
              w: Weights | None = None) -> "Ctx":
        images = list(s.exec(select(ListingImage).where(ListingImage.listing_id == listing.id)).all())
        seller = s.get(Seller, listing.seller_id) if listing.seller_id else None
        return cls(s=s, listing=listing, q=q, w=w or load_weights(), market=market, seller=seller, images=images)

    @property
    def text(self) -> str:
        return f"{self.listing.title}\n{self.listing.description or ''}"

    @property
    def high_value(self) -> bool:
        ref = max(self.listing.price or 0, self.market.median if self.market else 0)
        return ref >= self.w.thresholds["high_value_usd"]

    @property
    def account_age_days(self) -> int | None:
        joined: date | None = self.seller.joined if self.seller else None
        return (utcnow().date() - joined).days if joined else None

    def likely_cross_post(self, other: Listing) -> bool:
        """Same item on another platform at about the same price from an account that is not brand new:
        most likely one person listing in two places. Accounts on different platforms can never be
        compared (and Sift does not try), so this is judged on the listings alone."""
        mine = self.listing
        if other.platform == mine.platform or other.removed_at is not None or not (mine.price and other.price):
            return False
        age = self.account_age_days
        if age is not None and age < self.t("new_account_days"):
            return False
        return abs(mine.price - other.price) / max(mine.price, other.price) <= self.t("cross_post_price_gap")

    def t(self, name: str) -> float:
        return self.w.thresholds[name]

    def add(self, signal_id: str, title: str, evidence: Any, source: str = "rule") -> None:
        spec = self.w.signals[signal_id]  # KeyError = a signal id missing from weights.yaml
        if any(x.id == signal_id for x in self.signals):
            return
        self.signals.append(Signal(id=signal_id, family=spec.family, severity=spec.severity, weight=spec.weight,
                                   title=title, evidence=str(evidence), source=source))
