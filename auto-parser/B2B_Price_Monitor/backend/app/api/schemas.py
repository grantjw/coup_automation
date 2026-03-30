from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel


# --- Request schemas ---

class WebsiteItemCreate(BaseModel):
    item_name: str
    url: str
    login_id: str
    login_pw: str
    search_keyword: str
    product_name: str
    item_selector: str | None = None
    initial_price: str | None = None
    vendor_name: str | None = None


class SheetItemCreate(BaseModel):
    item_name: str
    sheet_url: str
    sheet_index: int | None = None
    cell_range: str | None = None  # legacy: e.g. "E434:F434"
    vendor_name: str | None = None
    sheet_fields: str | None = None  # JSON: [{"name": "item_name", "cell": "J114"}, ...]
    sheet_expected_values: str | None = None  # JSON: {"item_name": "...", "size": "..."}


class ItemUpdate(BaseModel):
    """Partial update — only provided fields are applied."""
    item_name: str | None = None
    vendor_name: str | None = None
    url: str | None = None
    login_id: str | None = None
    login_pw: str | None = None
    search_keyword: str | None = None
    product_name: str | None = None
    item_selector: str | None = None
    sheet_url: str | None = None
    sheet_index: int | None = None
    cell_range: str | None = None
    sheet_fields: str | None = None
    sheet_expected_values: str | None = None


class DiscoverRequest(BaseModel):
    url: str
    login_id: str
    login_pw: str
    search_keyword: str


# --- Response schemas ---

class TrackedItemResponse(BaseModel):
    id: int
    item_name: str
    source_type: str
    is_active: bool
    last_price: str | None
    last_checked_at: datetime | None
    created_at: datetime
    vendor_name: str | None = None
    alert_status: str | None = None
    alert_detail: str | None = None

    # Website fields
    url: str | None = None
    login_id: str | None = None
    search_keyword: str | None = None
    product_name: str | None = None

    # Sheet fields
    sheet_url: str | None = None
    sheet_index: int | None = None
    cell_range: str | None = None
    sheet_fields: str | None = None
    sheet_expected_values: str | None = None

    model_config = {"from_attributes": True}


class PriceHistoryResponse(BaseModel):
    id: int
    item_id: int
    old_price: str | None
    new_price: str
    changed_at: datetime

    model_config = {"from_attributes": True}


class CheckLogResponse(BaseModel):
    id: int
    item_id: int
    status: str
    price_found: str | None
    error_message: str | None
    checked_at: datetime

    model_config = {"from_attributes": True}


class DiscoveredItemResponse(BaseModel):
    product_name: str
    item_name: str
    price: str


class DailyPricePoint(BaseModel):
    date: str  # YYYY-MM-DD
    price: str
