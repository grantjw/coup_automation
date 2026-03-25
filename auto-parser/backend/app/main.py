from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router, VENDORS
from app.config import settings
from app.db import async_session
from app.ingest.refresh import refresh_all


log = logging.getLogger(__name__)

_refresh_task: asyncio.Task | None = None


async def _do_refresh():
    """Run a full refresh of all vendor data."""
    log.info("Auto-refresh: starting refresh of %d vendors...", len(VENDORS))
    try:
        async with async_session() as db:
            results = await refresh_all(db=db, vendors=VENDORS)
            for r in results:
                status = r.get("status", "?")
                inserted = r.get("inserted", 0)
                log.info(
                    "Auto-refresh: %s (%s) → %s, %d rows",
                    r.get("vendor_id"), r.get("vendor_name"), status, inserted,
                )
    except Exception:
        log.exception("Auto-refresh failed")


async def _periodic_refresh():
    """Background task: refresh data on startup, then every N seconds."""
    # Initial refresh on startup
    await _do_refresh()

    interval = settings.auto_refresh_interval_seconds
    log.info("Auto-refresh: next refresh in %d seconds (%d hours)", interval, interval // 3600)
    while True:
        await asyncio.sleep(interval)
        await _do_refresh()
        log.info("Auto-refresh: next refresh in %d seconds", interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _refresh_task
    # Start background refresh task
    _refresh_task = asyncio.create_task(_periodic_refresh())
    log.info("Background auto-refresh task started")
    yield
    # Cleanup
    if _refresh_task and not _refresh_task.done():
        _refresh_task.cancel()
        try:
            await _refresh_task
        except asyncio.CancelledError:
            pass
    log.info("Background auto-refresh task stopped")


def create_app() -> FastAPI:
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))

    app = FastAPI(title="B2B Price Finder", version="0.1.0", lifespan=lifespan)

    # Dev CORS for Vite
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5180", "http://127.0.0.1:5180", "http://localhost:8001"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
