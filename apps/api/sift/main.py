import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from sift.adapters.browser import pool
from sift.api import detail, search, settings, watchlists
from sift.config import get_settings
from sift.db.session import migrate, new_session
from sift.pipeline.images import MOCK_IMAGE_DIR, MOCK_PREFIX
from sift.scheduler import start as start_scheduler
from sift.seed import seed_db

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.INFO))
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    st = get_settings()
    migrate()
    if st.adapter_mode == "mock":
        with new_session() as s:
            await seed_db(s)
    scheduler = start_scheduler() if st.scheduler_enabled else None
    log.info("sift_started", adapter_mode=st.adapter_mode, llm=st.llm_provider, scheduler=bool(scheduler))
    yield
    if scheduler:
        scheduler.shutdown(wait=False)
    await pool.close()


app = FastAPI(title="Sift", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","),
                   allow_methods=["*"], allow_headers=["*"])
for module in (search, detail, settings, watchlists):
    app.include_router(module.router)
if MOCK_IMAGE_DIR.is_dir():
    app.mount(MOCK_PREFIX.rstrip("/"), StaticFiles(directory=MOCK_IMAGE_DIR), name="mock-images")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
