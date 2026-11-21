from typing import Literal

from pydantic import BaseModel, ConfigDict

from sift.llm.provider import UNTRUSTED_RULES, get_llm
from sift.query.schema import Condition, StructuredQuery

SYSTEM = f"""You turn one shopping request into a structured marketplace search for second-hand goods.

Fields:
- keywords: the item itself as short lowercase search words ("rtx", "3090"). No prices, places, conditions or filler.
- must_include: phrases the buyer says the listing must contain. Usually empty.
- exclude: things the buyer does not want, one short lowercase term each ("mining", "parts", "icloud locked").
- min_price / max_price: numbers in USD, or null.
- location: a place the buyer named, or null. radius_miles: integer, or null.
- condition: any of "new", "used", "refurb", "parts" the buyer asked for, or null. "sealed" means "new".
- pickup_only: true only if they want local pickup only. shipping_ok: true only if they said shipping is fine.
- category_hint: "gpu", "laptop", "console", "phone", or another short lowercase noun, or null.
- platforms: the marketplaces they named, out of "ebay", "offerup", "facebook". Empty list means all of them.
- canonical_item: the full product name if you are confident ("NVIDIA GeForce RTX 3090 24GB"), else null.

Never invent a constraint the request does not state. {UNTRUSTED_RULES}"""


class LLMQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keywords: list[str]
    must_include: list[str]
    exclude: list[str]
    min_price: float | None
    max_price: float | None
    location: str | None
    radius_miles: int | None
    condition: list[Condition] | None
    pickup_only: bool | None
    shipping_ok: bool | None
    category_hint: str | None
    platforms: list[Literal["ebay", "offerup", "facebook"]]
    canonical_item: str | None


async def parse(text: str) -> StructuredQuery | None:
    """None when the LLM is off, failed, or returned something unusable."""
    out = await get_llm().complete(SYSTEM, "Shopping request:", LLMQuery, tier="fast", untrusted=text)
    if out is None or not out.keywords:
        return None
    data = out.model_dump()
    if not data["platforms"]:
        del data["platforms"]
    lo, hi = data["min_price"], data["max_price"]
    if lo is not None and hi is not None and lo > hi:
        data["min_price"], data["max_price"] = hi, lo
    for k in ("min_price", "max_price", "radius_miles"):
        if data[k] is not None and data[k] <= 0:
            data[k] = None
    data["keywords"] = [k.lower().strip() for k in data["keywords"] if k.strip()][:12]
    data["exclude"] = [e.lower().strip() for e in data["exclude"] if e.strip()][:12]
    data["condition"] = data["condition"] or None
    return StructuredQuery(**data)
