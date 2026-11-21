"""Runs every signal, then computes the trust score. Deterministic and rule-based first.

The LLM contributes a summary and a clamped adjustment only; a critical signal caps the score
no matter what the LLM (or any reassuring signal) says.
"""

import re

from rapidfuzz import fuzz
from sqlmodel import Session

from sift.api.schemas import MarketOut
from sift.db.models import Listing
from sift.query.schema import StructuredQuery
from sift.risk.context import Ctx, Weights
from sift.risk.models import Level, MatchResult, RiskReport
from sift.risk.review import LlmReview
from sift.risk.signals.history import history_signals
from sift.risk.signals.images import image_signals
from sift.risk.signals.price import price_signals, round_price_signal
from sift.risk.signals.seller import seller_signals
from sift.risk.signals.text import text_signals
from sift.risk.textutil import exclusion_hit
from sift.risk.validators import Verdict, detect, validate

NOT_A_MATCH = 20  # below this the listing is something else entirely and is hidden (still counted)
PRICE_MIN_MATCH = 60  # below this, comparing its price to the item's market price means nothing


def _norm(text: str) -> str:
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text.lower())
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _verdict(listing: Listing, q: StructuredQuery) -> Verdict:
    category = q.category_hint or detect(listing.title)[0]
    return validate(category, f"{q.canonical_item or ''} {q.text}", listing.title, listing.description or "")


def hidden_reason(listing: Listing, q: StructuredQuery) -> str | None:
    """Why the buyer's own filters drop this listing, or None. Hidden listings are counted, not shown."""
    text = f"{listing.title}\n{listing.description or ''}"
    for term in q.exclude:
        if (ev := exclusion_hit(term, text)) is not None:
            return f"you excluded “{term}”: “{ev}”"
    for phrase in q.must_include:
        if _norm(phrase) not in _norm(text):
            return f"does not mention “{phrase}”"
    if q.condition and listing.condition and listing.condition not in q.condition:
        return f"condition is {listing.condition}"
    if listing.price is not None:
        if q.max_price is not None and listing.price > q.max_price:
            return f"${listing.price:,.0f} is over your ${q.max_price:,.0f} limit"
        if q.min_price is not None and listing.price < q.min_price:
            return f"${listing.price:,.0f} is under your ${q.min_price:,.0f} minimum"
    if q.pickup_only and q.radius_miles and listing.distance_miles is not None \
            and listing.distance_miles > q.radius_miles:
        return f"{listing.distance_miles:.0f} mi away, outside your {q.radius_miles} mi pickup radius"
    return None


def evaluate_match(listing: Listing, q: StructuredQuery) -> MatchResult:
    """How well the listing matches what was asked for. Separate from trust."""
    v = _verdict(listing, q)
    base = fuzz.token_set_ratio(_norm(q.text), _norm(listing.title)) if q.keywords else 100.0
    score = int(max(0, min(v.cap, base + v.delta)))
    hidden = hidden_reason(listing, q)
    if hidden is None and score < NOT_A_MATCH:
        why = v.notes[0] if v.notes else "the title does not mention it"
        hidden = f"not what you searched for ({score}% match: {why})"
    return MatchResult(score=score, notes=v.notes, hidden_reason=hidden)


def _level(score: int, w: Weights) -> Level:
    if score >= w.levels["trusted"]:
        return "trusted"
    if score >= w.levels["ok"]:
        return "ok"
    return "caution" if score >= w.levels["caution"] else "high_risk"


def _apply_review(ctx: Ctx, review: LlmReview) -> None:
    """LLM findings become signals only with evidence we can verify in the listing itself."""
    haystack = _norm(ctx.text)
    proven = [i for i in review.inconsistencies if len(_norm(i.quote)) >= 4 and _norm(i.quote) in haystack]
    if proven:
        ctx.add("llm_inconsistency", "Listing contradicts itself",
                "; ".join(f"{i.problem.strip()[:120]}: “{i.quote.strip()[:120]}”" for i in proven[:3]), source="llm")
    if review.photo_shows_item is False and review.photo_confidence >= 0.7:
        ctx.add("vision_item_mismatch", "Photos do not appear to show the item",
                f"vision check, {review.photo_confidence:.0%} confident", source="llm")
    if review.photo_concerns and review.photo_confidence >= 0.5:
        ctx.add("vision_concern", "Concerns visible in the photos",
                "; ".join(c.strip()[:100] for c in review.photo_concerns[:3]), source="llm")


def assess(s: Session, listing: Listing, q: StructuredQuery, market: MarketOut | None = None,
           review: LlmReview | None = None, w: Weights | None = None) -> RiskReport:
    ctx = Ctx.build(s, listing, q, market, w)
    verdict = _verdict(listing, q)
    if evaluate_match(listing, q).score >= PRICE_MIN_MATCH:
        price_signals(ctx)  # the market price is for the item asked for; a 3080 is not a cheap 3090
    text_signals(ctx)
    image_signals(ctx)
    seller_signals(ctx)
    history_signals(ctx)
    for signal_id, title, evidence in verdict.flags:
        ctx.add(signal_id, title, evidence)
    round_price_signal(ctx)
    if review is not None:
        _apply_review(ctx, review)

    score = ctx.w.base - sum(sig.weight for sig in ctx.signals)
    limit = ctx.w.llm_max_adjust
    adjustment = max(-limit, min(limit, review.adjustment)) if review is not None else 0
    score = max(0.0, min(100.0, score + adjustment))
    hard = [sig.title for sig in ctx.signals if sig.severity == "critical"]
    if hard:  # applied last, so nothing above can lift it
        score = min(score, ctx.w.caps["critical"])
    order = {"critical": 0, "high": 1, "med": 2, "low": 3, "info": 4}
    final = int(round(score))
    return RiskReport(
        trust_score=final, level=_level(final, ctx.w),
        signals=sorted(ctx.signals, key=lambda x: (order[x.severity], -x.weight)),
        llm_summary=review.summary.strip()[:500] if review is not None and review.summary.strip() else None,
        llm_adjustment=adjustment, hard_flags=hard)
