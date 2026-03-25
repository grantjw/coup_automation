from __future__ import annotations

import asyncio
import csv
import io
import logging
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from pathlib import Path
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AddVendorRequest,
    DebugResponse,
    KeywordSearchHit,
    KeywordSearchResponse,
    RefreshResponse,
    SearchRequest,
    SearchResponse,
    SearchHit,
    UpdateCredentialsRequest,
    VendorSyncOut,
)
from app.config import settings
from app.db import get_db
from app.ingest.fetchers.api_private import fetch_private_api
from app.ingest.fetchers.pubhtml import fetch_pubhtml
from app.ingest.fetchers.public_csv import fetch_public_csv
from app.ingest.fetchers.public_gviz import fetch_public_gviz
from app.ingest.refresh import get_vendor_syncs, refresh_all, refresh_vendor
from app.ingest.sheets import build_sheet_row_link
from app.models import PriceRow, RawGridRow
from app.parser.heuristic import detect_header, extract_rows
from app.search.matcher import score_match
from app.text.normalize import normalize_korean_text
from app.vendors import Vendor, generate_vendor_id, load_vendors, parse_sheet_url, save_vendors

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

BACKEND_DIR = Path(__file__).resolve().parents[2]
VENDORS_YAML = BACKEND_DIR / "vendors.yaml"
VENDORS: list[Vendor] = load_vendors(VENDORS_YAML)
VENDOR_BY_ID: dict[str, Vendor] = {v.vendor_id: v for v in VENDORS}


def _rebuild_index():
    global VENDOR_BY_ID
    VENDOR_BY_ID = {v.vendor_id: v for v in VENDORS}


@router.get("/vendors", response_model=list[VendorSyncOut])
async def vendors(db: AsyncSession = Depends(get_db)) -> list[VendorSyncOut]:
    syncs = await get_vendor_syncs(db=db)
    by_id = {s.vendor_id: s for s in syncs}
    out: list[VendorSyncOut] = []
    for v in VENDORS:
        s = by_id.get(v.vendor_id)
        hints = v.hints or {}
        has_cred = bool(hints.get("login_id") or hints.get("credential_env_id"))
        login_id = hints.get("login_id") or ""
        out.append(
            VendorSyncOut(
                vendor_id=v.vendor_id,
                vendor_name=v.vendor_name,
                source_url=v.source_url,
                access_mode=v.access_mode,
                has_credentials=has_cred,
                login_id=login_id if v.access_mode == "web_download" else None,
                last_attempt_at=(s.last_attempt_at if s else None),
                last_success_at=(s.last_success_at if s else None),
                last_error=(s.last_error if s else None),
                last_row_count=(s.last_row_count if s else None),
            )
        )
    return out


@router.post("/vendors", response_model=VendorSyncOut)
async def add_vendor(req: AddVendorRequest) -> VendorSyncOut:
    """Add a new vendor. Auto-detects mode from URL. Supports credentials for web_download vendors."""
    parsed = parse_sheet_url(req.url)
    vid = generate_vendor_id(VENDORS)
    name = req.vendor_name or f"Vendor {vid.replace('v', '')}"
    mode = req.access_mode or parsed["access_mode"]

    hints: dict | None = None
    if mode == "web_download":
        # Build AdminPlus-style hints with credentials stored directly
        url = parsed["source_url"]
        # Auto-detect AdminPlus login page and product list URL
        base_url = url.split("/partner")[0] if "/partner" in url else url.rstrip("/")
        # Extract the site slug (e.g., "ehrtnfl20002") from the URL
        import re as _re
        slug_match = _re.search(r'//([^.]+)\.adminplus\.co\.kr', url)
        slug = slug_match.group(1) if slug_match else ""

        hints = {
            "login_url": f"{base_url}/partner/login.html" if "/partner" not in url else url,
            "login_id_selector": "#memid",
            "login_pw_selector": "#admpwd",
            "login_submit_selector": "button",
            "product_list_url": f"{base_url}/partner/?mod=product&actpage=prt.list.{slug}" if slug else "",
            "download_button_selector": "input[value*='엑셀 다운로드']",
        }
        # Store credentials directly in hints (local app, not exposed publicly)
        if req.login_id:
            hints["login_id"] = req.login_id
        if req.login_pw:
            hints["login_pw"] = req.login_pw

        if not req.login_id or not req.login_pw:
            raise HTTPException(status_code=400, detail="Login ID and Password are required for web_download vendors")

    new_vendor = Vendor(
        vendor_id=vid,
        vendor_name=name,
        source_url=parsed["source_url"],
        access_mode=mode,
        sheet_id=parsed.get("sheet_id"),
        gids=parsed.get("gids"),
        all_tabs=True,
        hints=hints,
    )

    # Check for duplicate URL
    for v in VENDORS:
        if v.source_url == new_vendor.source_url:
            raise HTTPException(status_code=409, detail=f"URL already exists as vendor '{v.vendor_name}' ({v.vendor_id})")

    VENDORS.append(new_vendor)
    _rebuild_index()
    save_vendors(VENDORS_YAML, VENDORS)

    return VendorSyncOut(
        vendor_id=new_vendor.vendor_id,
        vendor_name=new_vendor.vendor_name,
        source_url=new_vendor.source_url,
        access_mode=new_vendor.access_mode,
        last_attempt_at=None,
        last_success_at=None,
        last_error=None,
        last_row_count=None,
    )


@router.post("/vendors/bulk-csv")
async def bulk_add_vendors_csv(file: UploadFile = File(...)):
    """Parse a CSV file and add vendors from '이름' + '상품리스트' columns. Skips empty rows."""
    raw = await file.read()
    # Try UTF-8 first, fall back to cp949 (common Korean encoding)
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        raise HTTPException(status_code=400, detail="Cannot decode CSV file. Tried UTF-8, CP949, EUC-KR.")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV has no header row.")

    # Find the columns (handle possible whitespace)
    name_col = None
    list_col = None
    for f in reader.fieldnames:
        stripped = f.strip()
        if stripped == "이름":
            name_col = f
        elif stripped == "상품리스트":
            list_col = f
    if name_col is None or list_col is None:
        raise HTTPException(
            status_code=400,
            detail=f"CSV must have '이름' and '상품리스트' columns. Found: {reader.fieldnames}",
        )

    added: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []

    for row_num, row in enumerate(reader, start=2):  # row 1 is header
        name = (row.get(name_col) or "").strip()
        url = (row.get(list_col) or "").strip()

        if not name or not url or url.upper() == "X":
            skipped.append({"row": str(row_num), "name": name, "reason": "empty name or url"})
            continue

        # Check for duplicate URL among existing vendors
        dup = next((v for v in VENDORS if v.source_url == url), None)
        if dup:
            skipped.append({"row": str(row_num), "name": name, "reason": f"URL already exists as '{dup.vendor_name}'"})
            continue

        try:
            parsed = parse_sheet_url(url)
            vid = generate_vendor_id(VENDORS)
            mode = parsed["access_mode"]

            # Skip web_download vendors (they need credentials we don't have)
            if mode == "web_download":
                skipped.append({"row": str(row_num), "name": name, "reason": "requires login (web_download)"})
                continue

            new_vendor = Vendor(
                vendor_id=vid,
                vendor_name=name,
                source_url=parsed["source_url"],
                access_mode=mode,
                sheet_id=parsed.get("sheet_id"),
                gids=parsed.get("gids"),
                all_tabs=True,
            )
            VENDORS.append(new_vendor)
            _rebuild_index()
            added.append({"vendor_id": vid, "vendor_name": name, "url": parsed["source_url"], "access_mode": mode})
        except Exception as e:
            errors.append({"row": str(row_num), "name": name, "error": str(e)})

    # Save once after all additions
    if added:
        save_vendors(VENDORS_YAML, VENDORS)

    return {"added": added, "skipped": skipped, "errors": errors}


@router.delete("/vendors/{vendor_id}")
async def delete_vendor(vendor_id: str, db: AsyncSession = Depends(get_db)):
    """Remove a vendor and its data."""
    idx = next((i for i, v in enumerate(VENDORS) if v.vendor_id == vendor_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="vendor not found")

    VENDORS.pop(idx)
    _rebuild_index()
    save_vendors(VENDORS_YAML, VENDORS)

    # Delete ingested rows for this vendor
    from sqlalchemy import delete as sa_delete
    await db.execute(sa_delete(PriceRow).where(PriceRow.vendor_id == vendor_id))
    await db.execute(sa_delete(RawGridRow).where(RawGridRow.vendor_id == vendor_id))
    # Delete sync record
    from app.models import VendorSync
    await db.execute(sa_delete(VendorSync).where(VendorSync.vendor_id == vendor_id))
    await db.commit()

    return {"ok": True, "deleted": vendor_id}


@router.patch("/vendors/{vendor_id}/credentials")
async def update_credentials(vendor_id: str, req: UpdateCredentialsRequest):
    """Update login credentials for a web_download vendor."""
    idx = next((i for i, v in enumerate(VENDORS) if v.vendor_id == vendor_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="vendor not found")

    old = VENDORS[idx]
    if old.access_mode != "web_download":
        raise HTTPException(status_code=400, detail="credentials only apply to web_download vendors")

    hints = dict(old.hints or {})
    hints["login_id"] = req.login_id
    hints["login_pw"] = req.login_pw

    # Replace vendor with updated hints (Vendor is frozen)
    from dataclasses import replace
    VENDORS[idx] = replace(old, hints=hints)
    _rebuild_index()
    save_vendors(VENDORS_YAML, VENDORS)

    return {"ok": True, "vendor_id": vendor_id}


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(db: AsyncSession = Depends(get_db)) -> RefreshResponse:
    results = await refresh_all(db=db, vendors=VENDORS)
    return RefreshResponse(results=results)


@router.post("/refresh/{vendor_id}")
async def refresh_single(vendor_id: str, db: AsyncSession = Depends(get_db)):
    """Refresh a single vendor. Used by the progress bar UI."""
    v = VENDOR_BY_ID.get(vendor_id)
    if not v:
        raise HTTPException(status_code=404, detail="vendor not found")
    result = await refresh_vendor(db=db, vendor=v)
    return result


@router.post("/search", response_model=SearchResponse)
async def search(req: SearchRequest, db: AsyncSession = Depends(get_db)) -> SearchResponse:
    qn = normalize_korean_text(req.query)
    if not qn:
        raise HTTPException(status_code=400, detail="empty query after normalization")

    min_score = req.min_score if req.min_score is not None else settings.default_min_score
    per_vendor_limit = req.per_vendor_limit if req.per_vendor_limit is not None else settings.default_per_vendor_limit

    vendor_ids = req.vendor_ids or None

    # Prefilter tokens: use up to 2 longest tokens to reduce DB load.
    tokens = [t for t in qn.split(" ") if len(t) >= 2]
    tokens = sorted(tokens, key=len, reverse=True)[:2]

    base_filters: list[Any] = []
    if vendor_ids:
        base_filters.append(PriceRow.vendor_id.in_(vendor_ids))
    if req.only_with_price:
        base_filters.append(PriceRow.price_value.is_not(None))

    def build_stmt(*, use_token_prefilter: bool) -> Any:
        filters: list[Any] = list(base_filters)
        if use_token_prefilter:
            for t in tokens:
                filters.append(PriceRow.product_name_norm.like(f"%{t}%"))

        stmt = select(PriceRow)
        if filters:
            stmt = stmt.where(and_(*filters))
        return stmt.limit(20000)

    rows = (await db.execute(build_stmt(use_token_prefilter=True))).scalars().all()
    # If the query is a single long token, LIKE prefilter can miss spaced variants (e.g. "흑대추 방울 토마토").
    # Fall back to a broader scan in that case.
    if not rows and tokens:
        rows = (await db.execute(build_stmt(use_token_prefilter=False))).scalars().all()

    per_vendor: dict[str, list[SearchHit]] = {}
    for r in rows:
        mr = score_match(qn, r.product_name_norm or r.product_name_raw)
        if mr.score < min_score:
            continue

        link = build_sheet_row_link(
            sheet_id=r.sheet_id,
            gid=r.gid,
            row_number=r.row_number,
            fallback_url=r.source_url,
        )

        hit = SearchHit(
            vendor_id=r.vendor_id,
            vendor_name=r.vendor_name,
            product_name_raw=r.product_name_raw,
            option_raw=r.option_raw,
            price_value=r.price_value,
            price_raw=r.price_raw,
            currency=r.currency,
            match_score=mr.score,
            match_method=mr.method,
            matched_tokens=mr.matched_tokens,
            source_url=r.source_url,
            sheet_id=r.sheet_id,
            gid=r.gid,
            tab_name=r.tab_name,
            row_number=r.row_number,
            source_row_link=link,
            updated_at=r.updated_at,
        )

        bucket = per_vendor.setdefault(r.vendor_id, [])
        bucket.append(hit)

    # Keep top N per vendor
    hits: list[SearchHit] = []
    for vid, bucket in per_vendor.items():
        bucket.sort(key=lambda x: x.match_score, reverse=True)
        hits.extend(bucket[:per_vendor_limit])

    hits.sort(key=lambda x: x.match_score, reverse=True)
    return SearchResponse(query_norm=qn, total_hits=len(hits), hits=hits)


def _find_matching_cells(query_norm: str, cells: list[str]) -> list[str]:
    """Return cell values that contain the query as a substring."""
    matched = []
    for c in cells:
        if not c or not c.strip():
            continue
        cn = normalize_korean_text(c)
        if query_norm in cn:
            matched.append(c.strip()[:100])  # truncate long cells
    return matched[:5]


@router.post("/keyword-search", response_model=KeywordSearchResponse)
async def keyword_search(req: SearchRequest, db: AsyncSession = Depends(get_db)) -> KeywordSearchResponse:
    """Keyword-focused search: scans ALL cells in every row, not just the product column.

    Falls back to raw_grid_rows for rows the parser never extracted.
    """
    import json as _json

    qn = normalize_korean_text(req.query)
    if not qn:
        raise HTTPException(status_code=400, detail="empty query after normalization")

    min_score = req.min_score if req.min_score is not None else 60
    per_vendor_limit = req.per_vendor_limit if req.per_vendor_limit is not None else settings.default_per_vendor_limit
    vendor_ids = req.vendor_ids or None

    tokens = [t for t in qn.split(" ") if len(t) >= 2]
    tokens = sorted(tokens, key=len, reverse=True)[:3]

    # --- Tier 1: Search all_cells_norm on price_rows ---
    filters: list[Any] = []
    if vendor_ids:
        filters.append(PriceRow.vendor_id.in_(vendor_ids))
    if req.only_with_price:
        filters.append(PriceRow.price_value.is_not(None))
    for t in tokens:
        filters.append(PriceRow.all_cells_norm.like(f"%{t}%"))

    stmt = select(PriceRow)
    if filters:
        stmt = stmt.where(and_(*filters))
    stmt = stmt.limit(5000)

    rows = (await db.execute(stmt)).scalars().all()

    hits: list[KeywordSearchHit] = []
    seen_keys: set[str] = set()

    for r in rows:
        mr = score_match(qn, r.all_cells_norm or r.product_name_norm or "")
        if mr.score < min_score:
            continue

        key = f"{r.vendor_id}:{r.row_number}"
        if key in seen_keys:
            continue
        seen_keys.add(key)

        raw_cells = (r.raw_row or {}).get("cells", [])
        matched_cells = _find_matching_cells(qn, raw_cells)

        link = build_sheet_row_link(
            sheet_id=r.sheet_id, gid=r.gid,
            row_number=r.row_number, fallback_url=r.source_url,
        )

        hits.append(KeywordSearchHit(
            vendor_id=r.vendor_id,
            vendor_name=r.vendor_name,
            product_name_raw=r.product_name_raw,
            option_raw=r.option_raw,
            price_value=r.price_value,
            price_raw=r.price_raw,
            currency=r.currency,
            match_score=mr.score,
            match_method=f"keyword:{mr.method}",
            matched_cells=matched_cells,
            source_url=r.source_url,
            sheet_id=r.sheet_id,
            gid=r.gid,
            tab_name=r.tab_name,
            row_number=r.row_number,
            source_row_link=link,
            updated_at=r.updated_at,
            source="parsed",
        ))

    # --- Tier 2: Search raw_grid_rows for rows parser missed ---
    raw_filters: list[Any] = []
    if vendor_ids:
        raw_filters.append(RawGridRow.vendor_id.in_(vendor_ids))
    for t in tokens:
        raw_filters.append(RawGridRow.all_cells_norm.like(f"%{t}%"))

    raw_stmt = select(RawGridRow)
    if raw_filters:
        raw_stmt = raw_stmt.where(and_(*raw_filters))
    raw_stmt = raw_stmt.limit(2000)

    raw_rows = (await db.execute(raw_stmt)).scalars().all()

    for rr in raw_rows:
        key = f"{rr.vendor_id}:{rr.row_number}"
        if key in seen_keys:
            continue
        seen_keys.add(key)

        mr = score_match(qn, rr.all_cells_norm)
        if mr.score < min_score:
            continue

        cells = _json.loads(rr.raw_cells_json) if rr.raw_cells_json else []
        matched_cells = _find_matching_cells(qn, cells)

        link = build_sheet_row_link(
            sheet_id=rr.sheet_id, gid=rr.gid,
            row_number=rr.row_number, fallback_url=rr.source_url,
        )

        display_name = next((c for c in cells if c and c.strip()), "(raw row)")

        hits.append(KeywordSearchHit(
            vendor_id=rr.vendor_id,
            vendor_name=rr.vendor_name,
            product_name_raw=display_name,
            option_raw=None,
            price_value=None,
            price_raw=None,
            currency="KRW",
            match_score=mr.score,
            match_method=f"keyword_raw:{mr.method}",
            matched_cells=matched_cells,
            source_url=rr.source_url,
            sheet_id=rr.sheet_id,
            gid=rr.gid,
            tab_name=rr.tab_name,
            row_number=rr.row_number,
            source_row_link=link,
            updated_at=rr.updated_at,
            source="raw_grid",
        ))

    # Sort by score, apply per-vendor limit
    hits.sort(key=lambda h: h.match_score, reverse=True)
    per_vendor: dict[str, int] = {}
    filtered_hits: list[KeywordSearchHit] = []
    for h in hits:
        count = per_vendor.get(h.vendor_id, 0)
        if count < per_vendor_limit:
            filtered_hits.append(h)
            per_vendor[h.vendor_id] = count + 1

    return KeywordSearchResponse(query_norm=qn, total_hits=len(filtered_hits), hits=filtered_hits)


@router.get("/debug/{vendor_id}", response_model=DebugResponse)
async def debug_vendor(
    vendor_id: str,
    gid: int | None = Query(default=None),
) -> DebugResponse:
    v = VENDOR_BY_ID.get(vendor_id)
    if not v:
        raise HTTPException(status_code=404, detail="unknown vendor")

    async with httpx.AsyncClient(headers={"User-Agent": "price-finder-mvp/0.1"}) as client:
        fetched_via: str | None = None
        grid: list[list[str]] = []

        if v.access_mode == "public_csv":
            if not v.sheet_id:
                raise HTTPException(status_code=400, detail="vendor missing sheet_id")
            use_gid = gid if gid is not None else (v.gids[0] if v.gids else 0)
            resp = await fetch_public_csv(sheet_id=v.sheet_id, gid=int(use_gid), client=client)
            fetched_via = resp.fetched_via
            grid = resp.grid
        elif v.access_mode == "public_gviz":
            if not v.sheet_id:
                raise HTTPException(status_code=400, detail="vendor missing sheet_id")
            use_gid = gid if gid is not None else (v.gids[0] if v.gids else 0)
            resp = await fetch_public_gviz(sheet_id=v.sheet_id, gid=int(use_gid), client=client)
            fetched_via = resp.fetched_via
            grid = resp.grid
        elif v.access_mode == "pubhtml":
            resp = await fetch_pubhtml(url=v.source_url, client=client)
            fetched_via = resp.fetched_via
            grid = resp.grid
        elif v.access_mode == "api_private":
            if not v.sheet_id:
                raise HTTPException(status_code=400, detail="vendor missing sheet_id")
            if not settings.google_service_account_json:
                raise HTTPException(status_code=400, detail="GOOGLE_SERVICE_ACCOUNT_JSON not set")
            tab_names = (v.hints or {}).get("tab_names") or []
            if not tab_names:
                raise HTTPException(status_code=400, detail="api_private requires hints.tab_names")
            # Just debug first tab
            resp = await asyncio.to_thread(
                fetch_private_api,
                sheet_id=v.sheet_id,
                tab_name=tab_names[0],
                service_account_json_path=settings.google_service_account_json,
            )
            fetched_via = resp.fetched_via
            grid = resp.grid
        else:
            raise HTTPException(status_code=400, detail=f"unknown access_mode={v.access_mode}")

    header = detect_header(grid, hints=v.hints)
    parsed = extract_rows(grid, header=header)
    sample = []
    for er in parsed.extracted[:20]:
        sample.append(
            {
                "row_number": er.source_row_idx + 1,
                "product_name_raw": er.product_name_raw,
                "option_raw": er.option_raw,
                "price_raw": er.price_raw,
                "price_value": er.price_value,
                "raw_row": er.raw_row,
            }
        )

    return DebugResponse(
        vendor_id=v.vendor_id,
        vendor_name=v.vendor_name,
        access_mode=v.access_mode,
        gid=gid,
        fetched_via=fetched_via,
        header_row_idx=header.header_row_idx,
        header_score=header.score,
        header_reasons=header.reasons,
        col_map=header.col_map,
        parse_reasons=parsed.reasons,
        sample_rows=sample,
    )
