import asyncio
import logging
from sqlalchemy import text
from app.db import engine
from app.base import Base
# Import all models so Base.metadata knows about their tables
import app.monitor.models  # noqa: F401
import app.compare.models  # noqa: F401
import app.vendor.models  # noqa: F401

log = logging.getLogger(__name__)

# Columns to add to existing tables (table, column_name, column_type)
_NEW_COLUMNS = [
    ("tracked_items", "vendor_name", "TEXT"),
    ("tracked_items", "alert_status", "VARCHAR(20)"),
    ("tracked_items", "alert_detail", "TEXT"),
    ("tracked_items", "sheet_fields", "TEXT"),
    ("tracked_items", "sheet_expected_values", "TEXT"),
    ("compare_items", "sheet_fields", "TEXT"),
    ("compare_items", "sheet_expected_values", "TEXT"),
    ("compare_items", "alert_status", "VARCHAR(20)"),
    ("compare_items", "alert_detail", "TEXT"),
]


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Add columns that may not exist yet (SQLite ALTER TABLE)
    async with engine.begin() as conn:
        for table, col, col_type in _NEW_COLUMNS:
            try:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                log.info("migrate: added column %s.%s", table, col)
            except Exception:
                pass  # column already exists

    print("Database initialized.")


if __name__ == "__main__":
    asyncio.run(init_db())
