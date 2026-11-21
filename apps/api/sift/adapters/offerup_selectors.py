"""Everything about OfferUp's page structure lives here, so a site change is a one-file fix.

All of it was read from pages captured by scripts/inspect_offerup.py (see tests/fixtures/offerup/).
OfferUp is a Next.js app: each page embeds its data as JSON in <script id="__NEXT_DATA__">, so
there are no CSS selectors to maintain, only JSON keys.
"""

BASE = "https://offerup.com"
SEARCH_URL = BASE + "/search"
ITEM_URL = BASE + "/item/detail/{listing_id}"
SELLER_URL = BASE + "/p/{user_id}"

NEXT_DATA_JS = "document.getElementById('__NEXT_DATA__')?.textContent ?? null"

# URL query parameters the search page honours (verified live: they come back in pageProps.searchFeedParams
# and the PRICE / DISTANCE / CONDITION filters report them as selected).
PARAM_QUERY = "q"
PARAM_PRICE_MIN = "price_min"
PARAM_PRICE_MAX = "price_max"
PARAM_RADIUS = "radius"
PARAM_CONDITION = "condition"
RADIUS_STEPS = [5, 10, 20, 30, 50, 80]  # the only values the distance slider offers; 80 is "Maximum"

# Our condition -> the CONDITION filter's value.
CONDITION_PARAM = {"new": "NEW", "used": "USED", "refurb": "REFURBISHED", "parts": "BROKEN"}
# Listing.condition is a numeric code. 100 (new) and 40 (used) were observed on live listings;
# the other three follow the same descending scale and should be re-checked when a fixture shows one.
CONDITION_CODE = {100: "new", 80: "new", 60: "refurb", 40: "used", 20: "parts"}

# pageProps keys
SEARCH_RESPONSE = "searchFeedResponse"
TILES = "looseTiles"
TILE_TYPE_LISTING = "LISTING"
APOLLO = "initialApolloState"
ROOT = "ROOT_QUERY"
LISTING_PREFIX = "listing("
USER_LISTINGS_PREFIX = "userListings"
PROFILE_PREFIX = "UserProfile:"
STATE_LISTED = "LISTED"

# Text that marks a bot check or block page (only trusted when the data script is also missing).
BLOCK_HINTS = ("captcha", "are you a human", "access denied", "unusual activity", "verify you are human")
