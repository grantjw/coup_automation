from __future__ import annotations

import asyncio
from pathlib import Path

from app.db import SessionLocal
from app.ingest.refresh import refresh_all
from app.vendors import load_vendors


async def main() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    vendors = load_vendors(backend_dir / "vendors.yaml")
    async with SessionLocal() as db:
        results = await refresh_all(db=db, vendors=vendors)
        for r in results:
            print(r)


if __name__ == "__main__":
    asyncio.run(main())

