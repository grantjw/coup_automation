from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel


# --- Request schemas ---

class CompareWebsiteItemCreate(BaseModel):
    item_name: str
    url: str
    login_id: str
    login_pw: str
    search_keyword: str
    product_name: str
    item_selector: str | None = None
    initial_price: str | None = None
    vendor_name: str | None = None


class CompareSheetItemCreate(BaseModel):
    item_name: str
    sheet_url: str
    sheet_index: int | None = None
    cell_range: str | None = None
    vendor_name: str | None = None
    sheet_fields: str | None = None
    sheet_expected_values: str | None = None


class CompareItemUpdate(BaseModel):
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


class PanelCreate(BaseModel):
    name: str


class PanelUpdate(BaseModel):
    name: str | None = None


class PanelAddItems(BaseModel):
    item_ids: list[int]


# --- Response schemas ---

class CompareItemResponse(BaseModel):
    id: int
    item_name: str
    vendor_name: str | None = None
    source_type: str
    is_active: bool
    last_price: str | None
    last_checked_at: datetime | None
    alert_status: str | None = None
    alert_detail: str | None = None
    created_at: datetime

    url: str | None = None
    login_id: str | None = None
    search_keyword: str | None = None
    product_name: str | None = None

    sheet_url: str | None = None
    sheet_index: int | None = None
    cell_range: str | None = None
    sheet_fields: str | None = None
    sheet_expected_values: str | None = None

    model_config = {"from_attributes": True}


class CompareCheckLogResponse(BaseModel):
    id: int
    item_id: int
    status: str
    price_found: str | None
    error_message: str | None
    checked_at: datetime

    model_config = {"from_attributes": True}


class DailyPricePoint(BaseModel):
    date: str
    price: str


class PanelItemResponse(BaseModel):
    id: int
    item_name: str
    vendor_name: str | None = None
    last_price: str | None
    alert_status: str | None = None
    alert_detail: str | None = None

    model_config = {"from_attributes": True}


class ChartPanelResponse(BaseModel):
    id: int
    name: str
    created_at: datetime
    items: list[PanelItemResponse] = []

    model_config = {"from_attributes": True}
