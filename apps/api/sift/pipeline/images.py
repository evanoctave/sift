"""Image loading and perceptual hashing (pHash + dHash)."""

import io
from dataclasses import dataclass

import httpx
import imagehash
import structlog
from PIL import Image

from sift.config import PKG_DIR

log = structlog.get_logger()

MOCK_IMAGE_DIR = PKG_DIR / "mock_data" / "images"
MOCK_PREFIX = "/mock-images/"
MAX_IMAGE_BYTES = 8_000_000
DUP_HAMMING = 6  # <= this many differing bits (of 64) on both hashes = same picture


@dataclass
class ImageInfo:
    phash: str
    dhash: str
    width: int
    height: int


def hash_image(data: bytes) -> ImageInfo:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    return ImageInfo(str(imagehash.phash(img)), str(imagehash.dhash(img)), img.width, img.height)


def hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def same_image(p1: str | None, d1: str | None, p2: str | None, d2: str | None) -> bool:
    if not (p1 and p2 and d1 and d2):
        return False
    return hamming(p1, p2) <= DUP_HAMMING and hamming(d1, d2) <= DUP_HAMMING + 4


async def load_image(url: str, client: httpx.AsyncClient | None = None) -> bytes | None:
    """Mock images are read from disk; anything else is a plain GET. Returns None on any failure."""
    if url.startswith(MOCK_PREFIX):
        path = MOCK_IMAGE_DIR / url.removeprefix(MOCK_PREFIX)
        return path.read_bytes() if path.is_file() else None
    if not url.startswith(("http://", "https://")):
        return None
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as c:
                r = await c.get(url)
        else:
            r = await client.get(url)
        r.raise_for_status()
        return r.content if len(r.content) <= MAX_IMAGE_BYTES else None
    except httpx.HTTPError as e:
        log.warning("image_fetch_failed", url=url, error=str(e))
        return None
