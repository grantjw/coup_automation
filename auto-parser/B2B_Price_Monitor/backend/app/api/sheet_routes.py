"""Shared sheet preview and discovery endpoints used by both monitor and compare."""
from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.fetchers.sheets import discover_from_ranges, fetch_grid_preview

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/sheet")


class SheetPreviewRequest(BaseModel):
    sheet_url: str
    sheet_index: int | None = None
    range_hint: str = "A1:Z100"


class FieldRange(BaseModel):
    name: str
    range: str


class SheetDiscoverRequest(BaseModel):
    sheet_url: str
    sheet_index: int | None = None
    field_ranges: list[FieldRange]


@router.post("/preview")
async def sheet_preview(body: SheetPreviewRequest):
    """Fetch a grid preview of a Google Sheet for the cell-selector UI."""
    try:
        result = await fetch_grid_preview(
            sheet_url=body.sheet_url,
            sheet_index=body.sheet_index,
            range_hint=body.range_hint,
        )
        return result
    except Exception as e:
        log.error("sheet preview failed: %s", e)
        raise HTTPException(500, f"Sheet preview failed: {e}")


@router.post("/discover")
async def sheet_discover(body: SheetDiscoverRequest):
    """
    Discover items from multi-field ranges.
    Returns a list of items with all field values and per-row cell references.
    """
    try:
        items = await discover_from_ranges(
            sheet_url=body.sheet_url,
            sheet_index=body.sheet_index,
            field_ranges=[{"name": f.name, "range": f.range} for f in body.field_ranges],
        )
        return items
    except Exception as e:
        log.error("sheet discover failed: %s", e)
        raise HTTPException(500, f"Sheet discovery failed: {e}")
