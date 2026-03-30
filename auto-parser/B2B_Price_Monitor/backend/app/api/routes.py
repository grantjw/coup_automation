from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.models import CheckLog, PriceHistory, TrackedItem
from app.api.schemas import (
    CheckLogResponse,
    DailyPricePoint,
    DiscoveredItemResponse,
    DiscoverRequest,
    ItemUpdate,
    PriceHistoryResponse,
    SheetItemCreate,
    TrackedItemResponse,
    WebsiteItemCreate,
)
from app.checker import check_all_items

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


# --- Items CRUD ---

@router.get("/items", response_model=list[TrackedItemResponse])
async def list_items(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(TrackedItem).order_by(TrackedItem.created_at.desc()))
    return result.scalars().all()


@router.post("/items/website", response_model=TrackedItemResponse)
async def add_website_item(body: WebsiteItemCreate, db: AsyncSession = Depends(get_db)):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    item = TrackedItem(
        item_name=body.item_name,
        source_type="website",
        url=body.url,
        login_id=body.login_id,
        login_pw=body.login_pw,
        search_keyword=body.search_keyword,
        product_name=body.product_name,
        item_selector=body.item_selector,
        last_price=body.initial_price,
        last_checked_at=now if body.initial_price else None,
        vendor_name=body.vendor_name,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@router.post("/items/sheet", response_model=TrackedItemResponse)
async def add_sheet_item(body: SheetItemCreate, db: AsyncSession = Depends(get_db)):
    item = TrackedItem(
        item_name=body.item_name,
        source_type="google_sheet",
        sheet_url=body.sheet_url,
        sheet_index=body.sheet_index,
        cell_range=body.cell_range,
        vendor_name=body.vendor_name,
        sheet_fields=body.sheet_fields,
        sheet_expected_values=body.sheet_expected_values,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db)):
    item = await db.get(TrackedItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    await db.delete(item)
    await db.commit()
    return {"ok": True}


@router.post("/items/bulk-delete")
async def bulk_delete_items(body: dict, db: AsyncSession = Depends(get_db)):
    ids = body.get("ids", [])
    if not ids:
        return {"ok": True, "deleted": 0}
    result = await db.execute(select(TrackedItem).where(TrackedItem.id.in_(ids)))
    items = result.scalars().all()
    for item in items:
        await db.delete(item)
    await db.commit()
    return {"ok": True, "deleted": len(items)}


@router.patch("/items/{item_id}/toggle")
async def toggle_item(item_id: int, db: AsyncSession = Depends(get_db)):
    item = await db.get(TrackedItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    item.is_active = not item.is_active
    await db.commit()
    return {"ok": True, "is_active": item.is_active}


@router.patch("/items/{item_id}", response_model=TrackedItemResponse)
async def update_item(item_id: int, body: ItemUpdate, db: AsyncSession = Depends(get_db)):
    item = await db.get(TrackedItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await db.commit()
    await db.refresh(item)
    return item


# --- Price history ---

@router.get("/items/{item_id}/history", response_model=list[PriceHistoryResponse])
async def get_price_history(item_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(PriceHistory)
        .where(PriceHistory.item_id == item_id)
        .order_by(PriceHistory.changed_at.desc())
        .limit(50)
    )
    return result.scalars().all()


@router.get("/items/{item_id}/logs", response_model=list[CheckLogResponse])
async def get_check_logs(item_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CheckLog)
        .where(CheckLog.item_id == item_id)
        .order_by(CheckLog.checked_at.desc())
        .limit(50)
    )
    return result.scalars().all()


@router.get("/items/{item_id}/daily-prices", response_model=list[DailyPricePoint])
async def get_daily_prices(item_id: int, db: AsyncSession = Depends(get_db)):
    """Return one price data point per day from successful check logs."""
    result = await db.execute(
        select(CheckLog)
        .where(CheckLog.item_id == item_id, CheckLog.status == "success")
        .order_by(CheckLog.checked_at.asc())
    )
    logs = result.scalars().all()

    # Group by date, take last successful price per day
    daily: dict[str, str] = {}
    for log_entry in logs:
        date_str = log_entry.checked_at.strftime("%Y-%m-%d")
        if log_entry.price_found:
            daily[date_str] = log_entry.price_found

    return [DailyPricePoint(date=d, price=p) for d, p in daily.items()]


# --- Manual check ---

@router.post("/check")
async def trigger_check():
    """Trigger an immediate price check for all active items."""
    asyncio.create_task(check_all_items())
    return {"ok": True, "message": "Check started"}


# --- Discovery (website) ---

@router.post("/discover", response_model=list[DiscoveredItemResponse])
async def discover_items(body: DiscoverRequest):
    """
    Discover all items matching a search keyword on a website.
    Used when adding a new website item — shows all available items to pick from.
    """
    from app.fetchers.website import discover_items as _discover

    try:
        items = await asyncio.to_thread(
            _discover,
            url=body.url,
            login_id=body.login_id,
            login_pw=body.login_pw,
            search_keyword=body.search_keyword,
        )
    except Exception as e:
        log.error("discover failed: %s", e)
        raise HTTPException(500, f"Discovery failed: {e}")

    return [
        DiscoveredItemResponse(
            product_name=i.product_name,
            item_name=i.item_name,
            price=i.price,
        )
        for i in items
    ]


# --- Recent changes ---

@router.get("/recent-changes")
async def recent_changes(db: AsyncSession = Depends(get_db)):
    """Return the most recent price changes across all items."""
    result = await db.execute(
        select(PriceHistory, TrackedItem.item_name)
        .join(TrackedItem, PriceHistory.item_id == TrackedItem.id)
        .order_by(PriceHistory.changed_at.desc())
        .limit(20)
    )
    rows = result.all()
    return [
        {
            "id": ph.id,
            "item_id": ph.item_id,
            "item_name": item_name,
            "old_price": ph.old_price,
            "new_price": ph.new_price,
            "changed_at": ph.changed_at.isoformat() if ph.changed_at else None,
        }
        for ph, item_name in rows
    ]


# --- Health ---

@router.get("/health")
async def health():
    return {"status": "ok"}
