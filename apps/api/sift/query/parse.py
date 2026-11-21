from sift.config import get_settings
from sift.query import llm_parser, regex_parser
from sift.query.schema import StructuredQuery
from sift.risk.validators import detect


async def parse_query(text: str) -> tuple[StructuredQuery, str]:
    """Returns (query, parser_name). The LLM goes first when enabled; regex is the fallback."""
    st = get_settings()
    q = await llm_parser.parse(text)
    if q is None:
        return regex_parser.parse(text, st.default_location, st.default_radius_miles), "regex"
    # Our own catalogue names win, so the validators and the market cache agree on what the item is.
    category, canonical = detect(" ".join(q.keywords))
    q.category_hint = category or q.category_hint
    q.canonical_item = canonical or q.canonical_item
    q.location = q.location or st.default_location
    q.radius_miles = q.radius_miles or st.default_radius_miles
    return q, "llm"
