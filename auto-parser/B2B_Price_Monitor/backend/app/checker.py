"""
Background price checker.
Runs periodically, fetches prices for all active tracked items,
compares with last known price, and sends notifications on changes.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.db import async_session
from app.models import CheckLog, PriceHistory, TrackedItem
from app.notifier.macos import notify_price_change

log = logging.getLogger(__name__)

MAX_RETRIES = 2


async def check_all_items() -> None:
    """Check prices for all active tracked items."""
    async with async_session() as db:
        result = await db.execute(
            select(TrackedItem).where(TrackedItem.is_active.is_(True))
        )
        items = result.scalars().all()

    log.info("checker: checking %d active items", len(items))

    for item in items:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                await _check_item(item)
                break
            except Exception as e:
                log.error(
                    "checker: item '%s' attempt %d/%d failed: %s",
                    item.item_name, attempt, MAX_RETRIES, e,
                )
                if attempt == MAX_RETRIES:
                    await _log_check(item.id, status="error", error_message=str(e))
                else:
                    await asyncio.sleep(5)


async def _check_item(item: TrackedItem) -> None:
    """Fetch current price for a single item and compare."""
    now = datetime.now(timezone.utc)

    if item.source_type == "website":
        from app.fetchers.website import fetch_price as website_fetch
        new_price = await asyncio.to_thread(
            website_fetch,
            url=item.url,
            login_id=item.login_id,
            login_pw=item.login_pw,
            search_keyword=item.search_keyword,
            product_name=item.product_name,
            item_name=item.item_name,
        )
    elif item.source_type == "google_sheet":
        from app.fetchers.sheets import fetch_price as sheets_fetch
        _item_name, new_price = await sheets_fetch(
            sheet_url=item.sheet_url,
            sheet_index=item.sheet_index,
            cell_range=item.cell_range,
        )
    else:
        raise ValueError(f"Unknown source_type: {item.source_type}")

    new_price = str(new_price).strip()
    old_price = item.last_price

    log.info(
        "checker: item '%s' — old=%s, new=%s",
        item.item_name, old_price, new_price,
    )

    # Update the item
    async with async_session() as db:
        db_item = await db.get(TrackedItem, item.id)
        db_item.last_price = new_price
        db_item.last_checked_at = now

        # Log the check
        db.add(CheckLog(
            item_id=item.id,
            status="success",
            price_found=new_price,
            checked_at=now,
        ))

        # If price changed, record history and notify
        if old_price is not None and old_price != new_price:
            log.info(
                "checker: PRICE CHANGED for '%s': %s → %s",
                item.item_name, old_price, new_price,
            )
            db.add(PriceHistory(
                item_id=item.id,
                old_price=old_price,
                new_price=new_price,
                changed_at=now,
            ))
            notify_price_change(
                item_name=item.item_name,
                old_price=old_price,
                new_price=new_price,
            )

        await db.commit()


async def _log_check(item_id: int, *, status: str, error_message: str | None = None) -> None:
    """Log a check attempt."""
    async with async_session() as db:
        db.add(CheckLog(
            item_id=item_id,
            status=status,
            error_message=error_message,
            checked_at=datetime.now(timezone.utc),
        ))
        await db.commit()


async def periodic_checker() -> None:
    """Background loop: check all items every interval."""
    log.info("checker: starting periodic checker (interval=%ds)", settings.check_interval_seconds)

    # Initial check on startup
    try:
        await check_all_items()
    except Exception as e:
        log.error("checker: initial check failed: %s", e)

    while True:
        await asyncio.sleep(settings.check_interval_seconds)
        try:
            await check_all_items()
        except Exception as e:
            log.error("checker: periodic check failed: %s", e)
