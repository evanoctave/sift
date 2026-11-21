"""Signals from the listing's own words: payment, contact, classic scam scripts, copied text."""

from sqlmodel import select

from sift.db.models import Listing, TextSignature
from sift.history.snapshots import jaccard, minhash, words
from sift.risk.context import Ctx
from sift.risk.textutil import first

NUMBER_WORD = r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)"
# (signal id, title, pattern, negatable)
PATTERNS: list[tuple[str, str, str, bool]] = [
    ("payment_gift_card", "Asks for gift cards",
     r"\bgift\s*cards?\b|\b(?:steam|itunes|apple|google\s+play|amazon|ebay|razer)\s+(?:gift\s*)?cards?\b", True),
    ("verification_code_request", "Wants to send you a verification code",
     r"\bgoogle\s+voice\b|\bverification\s+code\b|\b(?:send|text)\s+(?:you\s+)?a\s+(?:\d[- ]?digit\s+)?code\b"
     r"|\bverify\s+you(?:'re|\s+are)\s+(?:a\s+)?real\b", True),
    ("offplatform_payment", "Off-platform payment",
     r"\bzelle\b|\bcash\s*app\b|\bvenmo\b|\bpaypal\s+(?:friends|f\s*&\s*f|f\s*and\s*f|ff)\b"
     r"|\bfriends\s+(?:and|&|n)\s+family\b|\bf\s*&\s*f\b|\bapple\s+cash\b|\bchime\b", True),
    ("payment_wire_crypto", "Wire or crypto payment",
     r"\bwire\s+transfer\b|\bwestern\s+union\b|\bmoneygram\b|\bbank\s+transfer\b"
     r"|\b(?:pay|payment|accept|accepts|accepting|send|only)\b[^.\n]{0,30}\b(?:bitcoin|btc|crypto|usdt|ethereum)\b", True),
    ("obfuscated_contact", "Contact details written to dodge filters",
     rf"\b{NUMBER_WORD}(?:[\s-]+{NUMBER_WORD}){{2,}}\b|\b(?:at|\(at\)|\[at\])\s+\w+\s+(?:dot|d0t|\(dot\))\s+(?:com|net|org)\b"
     r"|\b\w+\s+(?:dot|d0t)\s+\w+\s+(?:at|\(at\))\s+\w+\s+(?:dot|d0t)\s+com\b", False),
    ("offplatform_contact", "Pushes you off the platform",
     r"\b(?:e-?mail|text|call|message|contact|reach|whatsapp|telegram|signal)\s+me\s+(?:at|on|@)"
     r"|\bwhats\s*app\b|\btelegram\b|\b[\w.+-]+@[\w-]+\.[a-z]{2,}\b|(?<!\w)@[a-z0-9_]{4,}\b"
     r"|(?:\+?1[\s.-]?)?\(?\b\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b|\bdon'?t\s+message\s+(?:me\s+)?here\b", False),
    ("script_military", "Seller says they are away (deployed / out of town)",
     r"\bdeployed\b|\bmilitary\b|\boverseas\b|\bout\s+of\s+(?:town|state|the\s+country)\b|\boil\s+rig\b"
     r"|\bon\s+a\s+ship\b|\bstationed\b", True),
    ("script_deposit", "Wants money before you see the item",
     r"\bdeposit\b|\bholding\s+fee\b|\bpay(?:ment)?\s+(?:first|upfront|up\s+front|in\s+advance)\b"
     r"|\bif\s+you\s+pay\s+first\b|\bfirst\s+to\s+pay\b", True),
    ("script_send_number", "Asks for your phone number",
     r"\bsend\s+(?:me\s+)?(?:your|ur)\s+(?:number|phone|cell|#)\b|\bserious\s+buyers?\s+only\b", False),
    ("script_third_party", "Selling for someone else",
     r"\bmy\s+(?:husband|wife|son|daughter|brother|sister|uncle|cousin|friend|boyfriend|girlfriend|ex)(?:'s|s)\b"
     r"|\bselling\s+(?:it\s+)?for\s+(?:a|my)\s+(?:friend|relative|family)\b", False),
    ("script_urgency", "Pressure to act fast",
     r"\bmust\s+go\s+(?:today|now|asap)\b|\bneeds?\s+(?:to\s+be\s+)?gone\b|\bmoving\s+(?:tomorrow|today)\b"
     r"|\btoday\s+only\b|\bwon'?t\s+last\b|\bact\s+fast\b", False),
]
SHIPPING_ONLY = r"\bshipping\s+only\b|\bship(?:s|ped)?\s+only\b|\bno\s+(?:meet\s*-?ups?|local\s+pick\s*-?up|pick\s*-?ups?)\b" \
                r"|\bcan(?:not|'t)\s+meet\b|\bonly\s+ship(?:ping)?\b"
LOCAL_PLATFORMS = {"offerup", "facebook"}


def text_signals(ctx: Ctx) -> None:
    text = ctx.text
    for signal_id, title, pattern, negatable in PATTERNS:
        if (ev := first(pattern, text, negatable)) is not None:
            ctx.add(signal_id, title, f"“{ev}”")
    if ctx.listing.platform in LOCAL_PLATFORMS and (ev := first(SHIPPING_ONLY, text, negatable=False)):
        ctx.add("script_shipping_only_local", "Shipping only, on a local-pickup platform", f"“{ev}”")

    desc = ctx.listing.description
    if ctx.listing.detail_fetched_at is not None and len(words(desc or "")) < ctx.t("vague_words"):
        shown = f"“{desc.strip()}”" if desc and desc.strip() else "no description at all"
        ctx.add("text_vague", "Vague description", f"{len(words(desc or ''))} words: {shown}")
    copied_text(ctx)


def copied_text(ctx: Ctx) -> None:
    """Same description under a different seller, on any platform."""
    mine = minhash(ctx.listing.description or "")
    if mine is None:
        return
    # ponytail: linear scan over every stored signature; switch to datasketch.MinHashLSH past ~50k listings.
    rows = ctx.s.exec(select(TextSignature).where(TextSignature.listing_id != ctx.listing.id)).all()
    best: tuple[float, TextSignature] | None = None
    for row in rows:
        if row.seller_id and row.seller_id == ctx.listing.seller_id:
            continue  # a seller reusing their own text is normal
        sim = jaccard(mine, row.minhash)
        if sim >= ctx.t("text_similarity") and (best is None or sim > best[0]):
            best = (sim, row)
    if best:
        other = ctx.s.get(Listing, best[1].listing_id)
        where = f"“{other.title}” on {other.platform}" if other else best[1].listing_id
        mine_at = ctx.listing.posted_at or ctx.listing.first_seen
        if other is not None and ctx.likely_cross_post(other):
            ctx.add("text_cross_posted", "Same description on another platform",
                    f"{best[0]:.0%} identical to {where} at a similar price; probably the same seller cross-posting")
        elif other is not None and (other.posted_at or other.first_seen) > mine_at:
            # this one was up first: tell the buyer, but do not penalise the probable original
            ctx.add("text_copied_by_newer", "This description was reused by a newer listing",
                    f"{best[0]:.0%} identical to {where}, posted later by a different account")
        else:
            ctx.add("text_copied_other_seller", "Description copied from another seller's listing",
                    f"{best[0]:.0%} identical to {where}, posted earlier by a different account")
