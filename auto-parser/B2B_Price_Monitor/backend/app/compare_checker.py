"""
Background price checker for compare items.
Same pattern as checker.py but for the Price Compare tab.
No notifications — this is passive comparison only.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.db import async_session
from app.models import CompareCheckLog, CompareItem
from app.notifier.macos import notify_item_missing as macos_notify_missing
from app.notifier.email import notify_item_missing as email_notify_missing

log = logging.getLogger(__name__)

MAX_RETRIES = 2


async def compare_check_all_items() -> None:
    """Check prices for all active compare items."""
    async with async_session() as db:
        result = await db.execute(
            select(CompareItem).where(CompareItem.is_active.is_(True))
        )
        items = result.scalars().all()

    log.info("compare_checker: checking %d active items", len(items))

    for item in items:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                await _check_item(item)
                break
            except Exception as e:
                log.error(
                    "compare_checker: item '%s' attempt %d/%d failed: %s",
                    item.item_name, attempt, MAX_RETRIES, e,
                )
                if attempt == MAX_RETRIES:
                    error_msg = str(e)
                    await _log_check(item.id, status="error", error_message=error_msg)

                    if "not found" in error_msg.lower():
                        await _set_item_missing(item, error_msg)
                else:
                    await asyncio.sleep(5)


async def _check_item(item: CompareItem) -> None:
    """Fetch current price for a single compare item."""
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
        import json as _json
        if item.sheet_fields:
            from app.fetchers.sheets import fetch_multi_field_with_validation
            fields = _json.loads(item.sheet_fields)
            expected = _json.loads(item.sheet_expected_values) if item.sheet_expected_values else None
            values, warnings = await fetch_multi_field_with_validation(
                sheet_url=item.sheet_url,
                sheet_index=item.sheet_index,
                fields=fields,
                expected_values=expected,
            )
            new_price = values.get("price", "")
            if warnings:
                log.warning("compare_checker: field warnings for '%s': %s", item.item_name, warnings)
            new_expected = {k: v for k, v in values.items() if k != "price"}
        else:
            from app.fetchers.sheets import fetch_price as sheets_fetch
            _item_name, new_price = await sheets_fetch(
                sheet_url=item.sheet_url,
                sheet_index=item.sheet_index,
                cell_range=item.cell_range,
            )
            new_expected = None
    else:
        raise ValueError(f"Unknown source_type: {item.source_type}")

    new_price = str(new_price).strip()

    log.info(
        "compare_checker: item '%s' — price=%s",
        item.item_name, new_price,
    )

    async with async_session() as db:
        db_item = await db.get(CompareItem, item.id)
        db_item.last_price = new_price
        db_item.last_checked_at = now
        db_item.alert_status = None
        db_item.alert_detail = None
        if item.sheet_fields and new_expected:
            import json as _json2
            db_item.sheet_expected_values = _json2.dumps(new_expected, ensure_ascii=False)

        db.add(CompareCheckLog(
            item_id=item.id,
            status="success",
            price_found=new_price,
            checked_at=now,
        ))

        await db.commit()


async def _log_check(item_id: int, *, status: str, error_message: str | None = None) -> None:
    """Log a check attempt."""
    async with async_session() as db:
        db.add(CompareCheckLog(
            item_id=item_id,
            status=status,
            error_message=error_message,
            checked_at=datetime.now(timezone.utc),
        ))
        await db.commit()


async def _set_item_missing(item: CompareItem, error_msg: str) -> None:
    """Mark a compare item as missing and fire alerts."""
    async with async_session() as db:
        db_item = await db.get(CompareItem, item.id)
        if not db_item:
            return
        db_item.alert_status = "item_missing"
        db_item.alert_detail = error_msg
        await db.commit()

    log.warning("compare_checker: ITEM MISSING — '%s' (vendor: %s)", item.item_name, item.vendor_name or "unknown")

    macos_notify_missing(
        item_name=item.item_name,
        vendor_name=item.vendor_name or "Unknown vendor",
        last_price=item.last_price or "N/A",
    )
    email_notify_missing(
        item_name=item.item_name,
        vendor_name=item.vendor_name or "Unknown vendor",
        last_price=item.last_price or "N/A",
        detail=error_msg,
    )


async def compare_periodic_checker() -> None:
    """Background loop: check all compare items every interval."""
    log.info("compare_checker: starting (interval=%ds)", settings.compare_interval_seconds)

    # Initial check on startup
    try:
        await compare_check_all_items()
    except Exception as e:
        log.error("compare_checker: initial check failed: %s", e)

    while True:
        await asyncio.sleep(settings.compare_interval_seconds)
        try:
            await compare_check_all_items()
        except Exception as e:
            log.error("compare_checker: periodic check failed: %s", e)
