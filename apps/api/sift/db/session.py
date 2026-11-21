from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, event
from sqlmodel import Session, create_engine

from sift.config import API_DIR, get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        return create_engine(url)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(engine, "connect")
    def _pragmas(conn: Any, _: Any) -> None:  # WAL: readers never block the writer (API + scan-once together)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")

    return engine


def new_session() -> Session:
    # ponytail: sync sessions inside async handlers; fine for one user on SQLite as long as every
    # writer commits before it awaits (a lock held across an await deadlocks the other tasks),
    # switch to AsyncSession if this ever serves concurrent users on Postgres.
    return Session(get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with new_session() as s:
        yield s


def migrate() -> None:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "sift" / "db" / "migrations"))
    command.upgrade(cfg, "head")
