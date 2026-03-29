"""B2B Price Monitor — FastAPI application."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.checker import periodic_checker
from app.compare_checker import compare_periodic_checker
from app.migrate import init_db
from app.api.routes import router
from app.api.compare_routes import router as compare_router
from app.api.sheet_routes import router as sheet_router
from app.api.vendor_routes import router as vendor_router

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(
            Path(__file__).resolve().parent.parent.parent / "data" / "monitor.log",
            encoding="utf-8",
        ),
    ],
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    log.info("B2B Price Monitor started on port %d", settings.server_port)
    checker_task = asyncio.create_task(periodic_checker())
    compare_task = asyncio.create_task(compare_periodic_checker())
    yield
    checker_task.cancel()
    compare_task.cancel()
    try:
        await checker_task
    except asyncio.CancelledError:
        pass
    try:
        await compare_task
    except asyncio.CancelledError:
        pass
    log.info("B2B Price Monitor stopped")


app = FastAPI(title="B2B Price Monitor", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(compare_router)
app.include_router(sheet_router)
app.include_router(vendor_router)

# Serve frontend static files if built
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
