from sift.config import get_settings
from sift.query.schema import StructuredQuery


async def parse_query(text: str) -> tuple[StructuredQuery, str]:
    """Returns (query, parser_name). Placeholder until the real parsers land."""
    st = get_settings()
    return StructuredQuery(keywords=text.split(), location=st.default_location,
                           radius_miles=st.default_radius_miles), "regex"
