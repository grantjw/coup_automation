from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.models import ChartPanel, ChartPanelItem, CompareCheckLog, CompareItem
from app.api.compare_schemas import (
    ChartPanelResponse,
    CompareCheckLogResponse,
    CompareItemResponse,
    CompareItemUpdate,
    CompareSheetItemCreate,
    CompareWebsiteItemCreate,
    DailyPricePoint,
    PanelAddItems,
    PanelCreate,
    PanelItemResponse,
    PanelUpdate,
)
from app.api.schemas import DiscoverRequest
from app.compare_checker import compare_check_all_items

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/compare")


# --- Items CRUD ---

@router.get("/items", response_model=list[CompareItemResponse])
async def list_items(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(CompareItem).order_by(CompareItem.created_at.desc()))
    return result.scalars().all()


@router.post("/items/website", response_model=CompareItemResponse)
async def add_website_item(body: CompareWebsiteItemCreate, db: AsyncSession = Depends(get_db)):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    item = CompareItem(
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


@router.post("/items/sheet", response_model=CompareItemResponse)
async def add_sheet_item(body: CompareSheetItemCreate, db: AsyncSession = Depends(get_db)):
    item = CompareItem(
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


@router.patch("/items/{item_id}", response_model=CompareItemResponse)
async def update_item(item_id: int, body: CompareItemUpdate, db: AsyncSession = Depends(get_db)):
    item = await db.get(CompareItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await db.commit()
    await db.refresh(item)
    return item


@router.post("/items/bulk-delete")
async def bulk_delete_items(body: dict, db: AsyncSession = Depends(get_db)):
    ids = body.get("ids", [])
    if not ids:
        return {"ok": True, "deleted": 0}
    result = await db.execute(select(CompareItem).where(CompareItem.id.in_(ids)))
    items = result.scalars().all()
    for item in items:
        await db.delete(item)
    await db.commit()
    return {"ok": True, "deleted": len(items)}


@router.delete("/items/{item_id}")
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db)):
    item = await db.get(CompareItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    await db.delete(item)
    await db.commit()
    return {"ok": True}


@router.patch("/items/{item_id}/toggle")
async def toggle_item(item_id: int, db: AsyncSession = Depends(get_db)):
    item = await db.get(CompareItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    item.is_active = not item.is_active
    await db.commit()
    return {"ok": True, "is_active": item.is_active}


@router.get("/items/{item_id}/daily-prices", response_model=list[DailyPricePoint])
async def get_daily_prices(item_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CompareCheckLog)
        .where(CompareCheckLog.item_id == item_id, CompareCheckLog.status == "success")
        .order_by(CompareCheckLog.checked_at.asc())
    )
    logs = result.scalars().all()

    daily: dict[str, str] = {}
    for log_entry in logs:
        date_str = log_entry.checked_at.strftime("%Y-%m-%d")
        if log_entry.price_found:
            daily[date_str] = log_entry.price_found

    return [DailyPricePoint(date=d, price=p) for d, p in daily.items()]


@router.get("/items/{item_id}/logs", response_model=list[CompareCheckLogResponse])
async def get_check_logs(item_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CompareCheckLog)
        .where(CompareCheckLog.item_id == item_id)
        .order_by(CompareCheckLog.checked_at.desc())
        .limit(50)
    )
    return result.scalars().all()


# --- Manual check ---

@router.post("/check")
async def trigger_check():
    asyncio.create_task(compare_check_all_items())
    return {"ok": True, "message": "Compare check started"}


# --- Discovery (reuse existing) ---

@router.post("/discover")
async def discover_items(body: DiscoverRequest):
    from app.fetchers.website import discover_items as _discover
    from app.api.schemas import DiscoveredItemResponse

    try:
        items = await asyncio.to_thread(
            _discover,
            url=body.url,
            login_id=body.login_id,
            login_pw=body.login_pw,
            search_keyword=body.search_keyword,
        )
    except Exception as e:
        log.error("compare discover failed: %s", e)
        raise HTTPException(500, f"Discovery failed: {e}")

    return [
        DiscoveredItemResponse(
            product_name=i.product_name,
            item_name=i.item_name,
            price=i.price,
        )
        for i in items
    ]


# --- Chart Panels ---

@router.get("/panels", response_model=list[ChartPanelResponse])
async def list_panels(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ChartPanel)
        .options(selectinload(ChartPanel.item_links).selectinload(ChartPanelItem.item))
        .order_by(ChartPanel.created_at.asc())
    )
    panels = result.scalars().all()

    response = []
    for panel in panels:
        items = [
            PanelItemResponse(
                id=link.item.id,
                item_name=link.item.item_name,
                vendor_name=link.item.vendor_name,
                last_price=link.item.last_price,
                alert_status=link.item.alert_status,
                alert_detail=link.item.alert_detail,
            )
            for link in panel.item_links
            if link.item is not None
        ]
        response.append(ChartPanelResponse(
            id=panel.id,
            name=panel.name,
            created_at=panel.created_at,
            items=items,
        ))
    return response


@router.post("/panels", response_model=ChartPanelResponse)
async def create_panel(body: PanelCreate, db: AsyncSession = Depends(get_db)):
    panel = ChartPanel(name=body.name)
    db.add(panel)
    await db.commit()
    await db.refresh(panel)
    return ChartPanelResponse(id=panel.id, name=panel.name, created_at=panel.created_at, items=[])


@router.patch("/panels/{panel_id}", response_model=ChartPanelResponse)
async def update_panel(panel_id: int, body: PanelUpdate, db: AsyncSession = Depends(get_db)):
    panel = await db.get(ChartPanel, panel_id)
    if not panel:
        raise HTTPException(404, "Panel not found")
    if body.name is not None:
        panel.name = body.name
    await db.commit()
    await db.refresh(panel)
    return ChartPanelResponse(id=panel.id, name=panel.name, created_at=panel.created_at, items=[])


@router.delete("/panels/{panel_id}")
async def delete_panel(panel_id: int, db: AsyncSession = Depends(get_db)):
    panel = await db.get(ChartPanel, panel_id)
    if not panel:
        raise HTTPException(404, "Panel not found")
    await db.delete(panel)
    await db.commit()
    return {"ok": True}


@router.post("/panels/{panel_id}/items")
async def add_items_to_panel(panel_id: int, body: PanelAddItems, db: AsyncSession = Depends(get_db)):
    panel = await db.get(ChartPanel, panel_id)
    if not panel:
        raise HTTPException(404, "Panel not found")

    # Get existing item IDs in this panel
    result = await db.execute(
        select(ChartPanelItem.item_id).where(ChartPanelItem.panel_id == panel_id)
    )
    existing_ids = {row[0] for row in result.all()}

    for item_id in body.item_ids:
        if item_id not in existing_ids:
            db.add(ChartPanelItem(panel_id=panel_id, item_id=item_id))

    await db.commit()
    return {"ok": True}


@router.delete("/panels/{panel_id}/items/{item_id}")
async def remove_item_from_panel(panel_id: int, item_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ChartPanelItem).where(
            ChartPanelItem.panel_id == panel_id,
            ChartPanelItem.item_id == item_id,
        )
    )
    link = result.scalar_one_or_none()
    if not link:
        raise HTTPException(404, "Item not in panel")
    await db.delete(link)
    await db.commit()
    return {"ok": True}
