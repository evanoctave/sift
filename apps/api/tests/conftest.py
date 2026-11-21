import pytest
from sqlmodel import SQLModel

import sift.db.models  # noqa: F401
from sift import adapters
from sift.config import get_settings
from sift.db.session import get_engine, new_session
from sift.seed import seed_db


@pytest.fixture(autouse=True)
async def env(tmp_path, monkeypatch):
    """Every test gets its own SQLite file, the mock adapters, no LLM and no network."""
    for k, v in dict(DATABASE_URL=f"sqlite:///{(tmp_path / 't.db').as_posix()}", ADAPTER_MODE="mock",
                     MOCK_DELAY_MS="0", LLM_PROVIDER="none", SCHEDULER_ENABLED="false",
                     EBAY_CLIENT_ID="", EBAY_CLIENT_SECRET="", NTFY_URL="", DISCORD_WEBHOOK_URL="",
                     SMTP_HOST="").items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    get_engine.cache_clear()
    adapters._instances.clear()
    SQLModel.metadata.create_all(get_engine())
    yield
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()


@pytest.fixture
async def session():
    with new_session() as s:
        await seed_db(s)
        yield s


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from sift.main import app

    return TestClient(app)  # no lifespan: tables come from create_all above
