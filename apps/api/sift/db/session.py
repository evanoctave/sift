from collections.abc import Iterator
from functools import lru_cache

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlmodel import Session, create_engine

from sift.config import API_DIR, get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=args)


def new_session() -> Session:
    # ponytail: sync sessions inside async handlers; fine for one user on SQLite,
    # switch to AsyncSession if this ever serves concurrent users on Postgres.
    return Session(get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with new_session() as s:
        yield s


def migrate() -> None:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "sift" / "db" / "migrations"))
    command.upgrade(cfg, "head")
