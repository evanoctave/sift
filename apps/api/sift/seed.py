"""Mock data generator.

`python -m sift.seed`  draws the synthetic product photos (deterministic) and checks their hashes.
`seed_db()`            plants the history that only our own snapshots can reveal (runs at startup in mock mode).
"""

import asyncio
import random
import zlib
from datetime import timedelta
from typing import Any

from PIL import Image, ImageDraw, ImageFilter
from sqlmodel import Session, select

from sift.adapters.mock import image_url, to_listing, to_seller
from sift.config import PKG_DIR
from sift.db.models import Listing, utcnow
from sift.history.snapshots import snapshot_listing, snapshot_seller, update_text_signature
from sift.mock_data.dataset import LISTINGS, OLD_LISTINGS, PRICE_HISTORY, SELLER_HISTORY
from sift.pipeline.enrich import hash_images
from sift.pipeline.images import MOCK_IMAGE_DIR, hash_image, same_image
from sift.pipeline.normalize import upsert_listing, upsert_seller

STOCK_DIR = PKG_DIR / "risk" / "stock_images"
W, H = 800, 600
BACKDROPS = [(92, 70, 52), (60, 64, 72), (120, 110, 98), (38, 44, 52), (84, 92, 80), (130, 120, 126), (70, 52, 60)]
ACCENTS = [(118, 185, 0), (220, 40, 40), (230, 230, 235), (0, 160, 220), (240, 160, 0), (150, 90, 220)]


def _jitter(c: tuple[int, int, int], rng: random.Random, n: int) -> tuple[int, int, int]:
    r, g, b = (max(0, min(255, v + rng.randint(-n, n))) for v in c)
    return (r, g, b)


def _gpu(d: ImageDraw.ImageDraw, rng: random.Random) -> None:
    accent, fans = rng.choice(ACCENTS), rng.choice([2, 3, 3])
    d.rounded_rectangle((40, 150, 760, 430), 24, fill=(28, 28, 32), outline=(70, 70, 78), width=4)
    y = 150 + rng.randint(0, 250)
    d.rectangle((40, y, 760, y + 18), fill=accent)
    for i in range(fans):
        cx = 40 + 720 * (i + 0.5) / fans
        d.ellipse((cx - 105, 185, cx + 105, 395), fill=(14, 14, 16), outline=(90, 90, 96), width=5)
        d.ellipse((cx - 28, 262, cx + 28, 318), fill=accent)
    d.rectangle((10, 140, 40, 440), fill=(170, 170, 176))
    d.rectangle((120, 430, 520, 456), fill=(196, 160, 60))


def _laptop(d: ImageDraw.ImageDraw, rng: random.Random) -> None:
    body = rng.choice([(180, 182, 188), (58, 60, 66), (210, 210, 214)])
    d.rounded_rectangle((150, 90, 650, 410), 16, fill=body)
    d.rectangle((168, 108, 632, 392), fill=_jitter(rng.choice(ACCENTS), rng, 60))
    y = 108 + rng.randint(20, 200)
    d.rectangle((168, y, 632, y + 50), fill=(20, 20, 24))
    d.polygon([(110, 410), (690, 410), (740, 500), (60, 500)], fill=body)
    d.rectangle((330, 440, 470, 485), fill=_jitter(body, rng, 20))


def _console(d: ImageDraw.ImageDraw, rng: random.Random) -> None:
    sealed = rng.random() < 0.4
    if sealed:
        d.rectangle((200, 80, 600, 520), fill=(240, 240, 244), outline=(30, 60, 160), width=10)
        d.rectangle((200, 80, 600, 80 + rng.randint(60, 160)), fill=(30, 60, 160))
    d.rounded_rectangle((330, 130, 470, 500), 40, fill=(18, 18, 22))
    d.rounded_rectangle((290, 110, 345, 520), 26, fill=(236, 236, 240))
    d.rounded_rectangle((455, 110, 510, 520), 26, fill=(236, 236, 240))
    if rng.random() < 0.6:
        x = rng.choice([80, 560])
        d.rounded_rectangle((x, 400, x + 170, 500), 40, fill=(230, 230, 236), outline=(40, 40, 48), width=5)


DRAW = {"gpu": _gpu, "laptop": _laptop, "console": _console}


def draw(kind: str, name: str, stock: bool = False) -> Image.Image:
    rng = random.Random(zlib.crc32(name.encode()))
    bg = (246, 246, 248) if stock else _jitter(rng.choice(BACKDROPS), rng, 18)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    if not stock:  # desk clutter so every "photo" has its own low-frequency structure
        for _ in range(rng.randint(5, 9)):
            x, y = rng.randint(-100, W), rng.randint(-100, H)
            box = (x, y, x + rng.randint(80, 420), y + rng.randint(60, 320))
            (d.ellipse if rng.random() < 0.4 else d.rectangle)(box, fill=_jitter(bg, rng, 45))
    item = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    DRAW[kind](ImageDraw.Draw(item), rng)
    if not stock:
        scale = rng.uniform(0.55, 0.95)
        item = item.resize((int(W * scale), int(H * scale))).rotate(rng.uniform(-28, 28), expand=True)
        if rng.random() < 0.5:
            item = item.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        pos = ((W - item.width) // 2 + rng.randint(-90, 90), (H - item.height) // 2 + rng.randint(-60, 60))
    else:
        pos = (0, 0)
    img.paste(item, pos, item)
    return img if stock else img.filter(ImageFilter.GaussianBlur(0.6))


def screenshot(kind: str, name: str) -> Image.Image:
    """A phone screenshot of somebody else's listing: tall, mostly flat UI."""
    shot = Image.new("RGB", (390, 844), (255, 255, 255))
    d = ImageDraw.Draw(shot)
    d.rectangle((0, 0, 390, 90), fill=(242, 242, 246))
    shot.paste(draw(kind, name).resize((390, 292)), (0, 90))
    for i, w in enumerate([300, 180, 340, 320, 260, 330, 120]):
        d.rounded_rectangle((20, 410 + i * 44, 20 + w, 428 + i * 44), 8, fill=(214, 214, 220))
    d.rounded_rectangle((20, 760, 370, 815), 26, fill=(0, 122, 255))
    return shot


def generate_images() -> None:
    MOCK_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    STOCK_DIR.mkdir(parents=True, exist_ok=True)
    kinds: dict[str, str] = {}
    for item in [*LISTINGS, *OLD_LISTINGS]:
        for n in item["images"]:
            kinds[n] = item["category"]
    originals: dict[str, tuple[str, str]] = {}
    for name, kind in sorted(kinds.items()):
        base = name.removesuffix("~re")
        path = MOCK_IMAGE_DIR / f"{name.replace('~re', '-re')}.jpg"
        if base.startswith("stock-"):
            img = draw(kind, base, stock=True)
            img.save(STOCK_DIR / f"{base}.jpg", quality=90)
        elif base.startswith("shot-"):
            img = screenshot(kind, base)
        else:
            img = draw(kind, base)
        if name.endswith("~re"):  # the thief's copy: downscaled and recompressed
            img.resize((560, 420)).save(path, quality=55)
        else:
            img.save(path, quality=85)
        info = hash_image(path.read_bytes())
        if not name.endswith("~re"):
            originals[name] = (info.phash, info.dhash)
        elif base in originals:
            assert same_image(info.phash, info.dhash, *originals[base]), f"{name}: re-encode drifted too far"
    names = sorted(originals)
    for i, a in enumerate(names):  # self-check: distinct photos must not look like duplicates
        for b in names[i + 1 :]:
            assert not same_image(*originals[a], *originals[b]), f"accidental near-duplicate: {a} / {b}"
    print(f"wrote {len(kinds)} images to {MOCK_IMAGE_DIR}")


async def seed_db(s: Session) -> None:
    """Idempotent: does nothing once the old listings exist."""
    if s.exec(select(Listing).where(Listing.native_id == OLD_LISTINGS[0]["id"])).first():
        return
    now = utcnow()
    for old in OLD_LISTINGS:
        d: dict[str, Any] = dict(old)
        upsert_seller(s, to_seller(d["platform"], d["seller"]))
        row = upsert_listing(s, to_listing(d, detail=True))
        row.category = d["category"]
        row.first_seen = now - timedelta(hours=d["hours_ago"])
        s.flush()
        await hash_images(s, row.id)
        update_text_signature(s, row)
        for days, price in d["price_history"]:
            row.price = price
            snapshot_listing(s, row, at=now - timedelta(days=days))
        row.last_seen = row.removed_at = now - timedelta(days=d["removed_days_ago"])
    for lid, history in PRICE_HISTORY.items():
        platform, native = lid.split(":")
        row = upsert_listing(s, to_listing(next(x for x in LISTINGS if x["id"] == native), detail=False))
        row.first_seen = now - timedelta(days=history[0][0])
        current = row.price
        for days, price in history:
            row.price = price
            snapshot_listing(s, row, at=now - timedelta(days=days))
        row.price = current
    for sid, seller_history in SELLER_HISTORY.items():
        platform, key = sid.split(":")
        seller = upsert_seller(s, to_seller(platform, key))
        current_rating = (seller.rating, seller.rating_count)
        for days, rating, count in seller_history:
            seller.rating, seller.rating_count = rating, count
            snapshot_seller(s, seller, at=now - timedelta(days=days))
        seller.rating, seller.rating_count = current_rating
        s.add(seller)
    s.commit()


if __name__ == "__main__":
    generate_images()
    from sift.db.session import migrate, new_session

    migrate()
    with new_session() as session:
        asyncio.run(seed_db(session))
    print("seeded history; image check:", image_url("gpu-e1-0"))
