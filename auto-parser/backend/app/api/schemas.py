from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, Field


class VendorSyncOut(BaseModel):
    vendor_id: str
    vendor_name: str
    source_url: str
    access_mode: str
    has_credentials: bool = False
    login_id: str | None = None  # shown as-is (not secret for local app)
    last_attempt_at: dt.datetime | None
    last_success_at: dt.datetime | None
    last_error: str | None
    last_row_count: int | None


class UpdateCredentialsRequest(BaseModel):
    login_id: str
    login_pw: str


class AddVendorRequest(BaseModel):
    url: str = Field(..., min_length=5)
    vendor_name: str | None = None
    access_mode: str | None = None  # override auto-detected mode
    # For web_download vendors (login-required sites)
    login_id: str | None = None
    login_pw: str | None = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    min_score: int | None = None
    vendor_ids: list[str] | None = None
    only_with_price: bool = False
    per_vendor_limit: int | None = None


class SearchHit(BaseModel):
    vendor_id: str
    vendor_name: str
    product_name_raw: str
    option_raw: str | None
    price_value: float | None
    price_raw: str | None
    currency: str
    match_score: float
    match_method: str
    matched_tokens: list[str]
    source_url: str
    sheet_id: str | None
    gid: str | None
    tab_name: str | None
    row_number: int | None
    source_row_link: str
    updated_at: dt.datetime


class SearchResponse(BaseModel):
    query_norm: str
    total_hits: int
    hits: list[SearchHit]


class KeywordSearchHit(BaseModel):
    vendor_id: str
    vendor_name: str
    product_name_raw: str
    option_raw: str | None
    price_value: float | None
    price_raw: str | None
    currency: str
    match_score: float
    match_method: str
    matched_cells: list[str]
    source_url: str
    sheet_id: str | None
    gid: str | None
    tab_name: str | None
    row_number: int | None
    source_row_link: str
    updated_at: dt.datetime
    source: str  # "parsed" or "raw_grid"


class KeywordSearchResponse(BaseModel):
    query_norm: str
    total_hits: int
    hits: list[KeywordSearchHit]


class RefreshResponse(BaseModel):
    results: list[dict[str, Any]]


class DebugResponse(BaseModel):
    vendor_id: str
    vendor_name: str
    access_mode: str
    gid: int | None = None
    fetched_via: str | None = None
    header_row_idx: int | None
    header_score: float
    header_reasons: list[str]
    col_map: dict[str, int]
    parse_reasons: list[str]
    sample_rows: list[dict[str, Any]]

