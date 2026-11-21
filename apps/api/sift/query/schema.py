from typing import Literal

from pydantic import BaseModel, Field

Condition = Literal["new", "used", "refurb", "parts"]
PLATFORMS = ["ebay", "offerup", "facebook"]


class StructuredQuery(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    must_include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    min_price: float | None = None
    max_price: float | None = None
    currency: Literal["USD"] = "USD"
    location: str | None = None
    radius_miles: int | None = None
    condition: list[Condition] | None = None
    pickup_only: bool | None = None
    shipping_ok: bool | None = None
    category_hint: str | None = None
    platforms: list[str] = Field(default_factory=lambda: list(PLATFORMS))
    canonical_item: str | None = None

    @property
    def text(self) -> str:
        return " ".join(self.keywords)
