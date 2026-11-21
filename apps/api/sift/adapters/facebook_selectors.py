"""Everything about Facebook Marketplace's page structure, in one place.

Read from pages captured by scripts/inspect_facebook.py. Marketplace pages embed their GraphQL
results in <script type="application/json"> tags; the nesting above the data changes often, so
the parser looks keys up by name anywhere in the tree instead of following a fixed path.
"""

SEARCH_URL = "https://www.facebook.com/marketplace/search/"
ITEM_URL = "https://www.facebook.com/marketplace/item/{listing_id}/"
SELLER_URL = "https://www.facebook.com/marketplace/profile/{user_id}/"
COOKIE_DOMAIN = "https://www.facebook.com"
LOGIN_COOKIE = "c_user"  # present only while logged in

# Returns the text of every embedded JSON script that mentions one of the given keys.
BLOBS_JS = """(keys) => [...document.querySelectorAll('script[type="application/json"]')]
  .map((s) => s.textContent || "").filter((t) => keys.some((k) => t.includes(k)))"""

# URL parameters, each verified against the filter values the page reported back.
PARAM_QUERY = "query"
PARAM_MIN_PRICE = "minPrice"
PARAM_MAX_PRICE = "maxPrice"
PARAM_RADIUS_KM = "radius"  # kilometres
PARAM_CONDITION = "itemCondition"  # "new" verified; other values are filtered on our side
PARAM_DELIVERY = "deliveryMethod"
DELIVERY_PICKUP = "local_pick_up"
KM_PER_MILE = 1.609344

# JSON keys
SEARCH = "marketplace_search"
DETAILS_PAGE = "marketplace_product_details_page"
PHOTOS = "listing_photos"
TITLE = "marketplace_listing_title"
SELLER = "marketplace_listing_seller"
DESCRIPTION = "redacted_description"

# attribute_data "Condition" values -> ours ("new" and "used_like_new" observed)
CONDITION = {"new": "new", "used_like_new": "used", "used_good": "used", "used_fair": "used"}

WALL_URL_HINTS = ("/login", "/checkpoint")
