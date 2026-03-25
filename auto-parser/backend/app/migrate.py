from __future__ import annotations

import asyncio

from sqlalchemy import text

from app.db import engine
from app.models import Base


async def run() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # Add all_cells_norm to price_rows for existing databases
        try:
            await conn.execute(text(
                "ALTER TABLE price_rows ADD COLUMN all_cells_norm TEXT DEFAULT ''"
            ))
        except Exception:
            pass  # Column already exists

        # Helpful pragmas for SQLite dev use.
        await conn.execute(text("PRAGMA journal_mode=WAL;"))
        await conn.execute(text("PRAGMA synchronous=NORMAL;"))


if __name__ == "__main__":
    asyncio.run(run())

