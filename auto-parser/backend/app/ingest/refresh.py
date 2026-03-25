from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Iterable
from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.ingest.discover import discover_public_gids, discover_pubhtml_gids
from app.ingest.fetchers.api_private import fetch_private_api
from app.ingest.fetchers.pubhtml import fetch_pubhtml
from app.ingest.fetchers.public_csv import fetch_public_csv
from app.ingest.fetchers.public_gviz import fetch_public_gviz
from app.ingest.fetchers.web_download import fetch_web_download, fetch_web_download_oauth
from app.ingest.sheets import parse_sheet_url
from app.models import PriceRow, RawGridRow, VendorSync
from app.parser.heuristic import detect_header, extract_rows
from app.text.normalize import normalize_cells_for_search, normalize_korean_text
from app.vendors import Vendor

log = logging.getLogger(__name__)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _chunk(iterable: Iterable[Any], n: int) -> Iterable[list[Any]]:
    buf: list[Any] = []
    for x in iterable:
        buf.append(x)
        if len(buf) >= n:
            yield buf
            buf = []
    if buf:
        yield buf


def _ingest_grid(
    *,
    grid: list[list[str]],
    vendor: Vendor,
    gid: int | str | None,
    tab_name: str | None,
    db: AsyncSession,
    hints: dict[str, Any] | None,
) -> int:
    """Parse a grid and add rows to the DB session. Returns count of rows added."""
    header = detect_header(grid, hints=hints)
    parsed_rows = extract_rows(grid, header=header)
    updated_at = _now()
    count = 0
    for er in parsed_rows.extracted:
        product_raw = er.product_name_raw
        product_norm = normalize_korean_text(product_raw)
        all_cells = normalize_cells_for_search(er.raw_row.get("cells", []))
        row = PriceRow(
            vendor_id=vendor.vendor_id,
            vendor_name=vendor.vendor_name,
            source_url=vendor.source_url,
            sheet_id=vendor.sheet_id,
            gid=str(gid) if gid is not None else None,
            tab_name=tab_name,
            tab_identifier=str(gid) if gid is not None else tab_name,
            row_number=er.source_row_idx + 1,
            raw_row=er.raw_row,
            product_name_raw=product_raw,
            product_name_norm=product_norm,
            all_cells_norm=all_cells,
            option_raw=er.option_raw,
            price_raw=er.price_raw,
            price_value=er.price_value,
            currency="KRW",
            updated_at=updated_at,
        )
        db.add(row)
        count += 1
    return count


def _ingest_raw_grid(
    *,
    grid: list[list[str]],
    vendor: Vendor,
    gid: int | str | None,
    tab_name: str | None,
    db: AsyncSession,
) -> int:
    """Store ALL non-empty grid rows into raw_grid_rows for keyword fallback search.

    This captures rows the parser skipped (above header, no product cell, etc.).
    """
    import json as _json

    updated_at = _now()
    count = 0
    for r_idx, row in enumerate(grid):
        cells = [str(c).strip() if c else "" for c in row]
        if not any(cells):
            continue
        all_norm = normalize_cells_for_search(cells)
        if not all_norm:
            continue
        raw = RawGridRow(
            vendor_id=vendor.vendor_id,
            vendor_name=vendor.vendor_name,
            source_url=vendor.source_url,
            sheet_id=vendor.sheet_id,
            gid=str(gid) if gid is not None else None,
            tab_name=tab_name,
            row_number=r_idx + 1,
            raw_cells_json=_json.dumps(cells, ensure_ascii=False),
            all_cells_norm=all_norm,
            updated_at=updated_at,
        )
        db.add(raw)
        count += 1
    return count


async def refresh_vendor(
    *,
    db: AsyncSession,
    vendor: Vendor,
) -> dict[str, Any]:
    started = _now()
    parsed = parse_sheet_url(vendor.source_url)

    sync = await db.get(VendorSync, vendor.vendor_id)
    if sync is None:
        sync = VendorSync(vendor_id=vendor.vendor_id, vendor_name=vendor.vendor_name)
        db.add(sync)

    sync.last_attempt_at = started
    sync.last_error = None
    sync.last_row_count = None

    # Clear previous rows for vendor (MVP simplicity)
    await db.execute(delete(PriceRow).where(PriceRow.vendor_id == vendor.vendor_id))
    await db.execute(delete(RawGridRow).where(RawGridRow.vendor_id == vendor.vendor_id))

    inserted = 0
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": "Mozilla/5.0 (price-finder-mvp/0.1)"},
            timeout=30,
        ) as client:

            if vendor.access_mode in ("public_csv", "public_gviz"):
                if not vendor.sheet_id:
                    raise RuntimeError("sheet_id missing for public mode vendor")

                # Discover all tabs
                gids: list[int] = []
                discovered = await discover_public_gids(sheet_id=vendor.sheet_id, client=client)
                if discovered:
                    gids = discovered
                    log.info("vendor=%s: discovered %d tabs: %s", vendor.vendor_id, len(gids), gids)
                else:
                    # Fall back to configured gids
                    gids = vendor.gids or ([int(parsed.gid)] if parsed.gid else [0])
                    log.info("vendor=%s: using configured gids: %s", vendor.vendor_id, gids)

                for gid in gids:
                    try:
                        if vendor.access_mode == "public_csv":
                            grid_resp = await fetch_public_csv(sheet_id=vendor.sheet_id, gid=int(gid), client=client)
                        else:
                            grid_resp = await fetch_public_gviz(sheet_id=vendor.sheet_id, gid=int(gid), client=client)

                        count = _ingest_grid(
                            grid=grid_resp.grid,
                            vendor=vendor,
                            gid=gid,
                            tab_name=None,
                            db=db,
                            hints=vendor.hints,
                        )
                        _ingest_raw_grid(grid=grid_resp.grid, vendor=vendor, gid=gid, tab_name=None, db=db)
                        inserted += count
                        log.info("vendor=%s gid=%s: ingested %d rows", vendor.vendor_id, gid, count)
                    except Exception as e:
                        log.warning("vendor=%s gid=%s: tab fetch failed: %s", vendor.vendor_id, gid, e)
                        continue

                    await db.flush()

            elif vendor.access_mode == "pubhtml":
                # Discover all tabs from the pubhtml page
                discovered_gids = await discover_pubhtml_gids(url=vendor.source_url, client=client)
                log.info("vendor=%s: discovered %d pubhtml tabs: %s", vendor.vendor_id, len(discovered_gids), discovered_gids)

                if discovered_gids:
                    # Fetch each tab separately
                    for gid in discovered_gids:
                        try:
                            grid_resp = await fetch_pubhtml(url=vendor.source_url, client=client, gid=gid)
                            count = _ingest_grid(
                                grid=grid_resp.grid,
                                vendor=vendor,
                                gid=gid,
                                tab_name=None,
                                db=db,
                                hints=vendor.hints,
                            )
                            _ingest_raw_grid(grid=grid_resp.grid, vendor=vendor, gid=gid, tab_name=None, db=db)
                            inserted += count
                            log.info("vendor=%s gid=%s: ingested %d rows", vendor.vendor_id, gid, count)
                        except Exception as e:
                            log.warning("vendor=%s gid=%s: pubhtml tab fetch failed: %s", vendor.vendor_id, gid, e)
                            continue
                        await db.flush()
                else:
                    # No tabs discovered — fetch the default page
                    grid_resp = await fetch_pubhtml(url=vendor.source_url, client=client)
                    count = _ingest_grid(
                        grid=grid_resp.grid,
                        vendor=vendor,
                        gid=None,
                        tab_name=None,
                        db=db,
                        hints=vendor.hints,
                    )
                    _ingest_raw_grid(grid=grid_resp.grid, vendor=vendor, gid=None, tab_name=None, db=db)
                    inserted += count

            elif vendor.access_mode == "web_download":
                hints = vendor.hints or {}
                if not hints.get("login_url"):
                    raise RuntimeError("web_download requires hints.login_url")

                if hints.get("login_method") == "google_oauth":
                    grid_resp = await asyncio.to_thread(
                        fetch_web_download_oauth, hints=hints, vendor_id=vendor.vendor_id,
                    )
                else:
                    grid_resp = await asyncio.to_thread(fetch_web_download, hints=hints)
                count = _ingest_grid(
                    grid=grid_resp.grid,
                    vendor=vendor,
                    gid=None,
                    tab_name=None,
                    db=db,
                    hints=hints,
                )
                _ingest_raw_grid(grid=grid_resp.grid, vendor=vendor, gid=None, tab_name=None, db=db)
                inserted += count
                log.info("vendor=%s: web_download ingested %d rows", vendor.vendor_id, count)
                await db.flush()

            elif vendor.access_mode == "api_private":
                if not vendor.sheet_id:
                    raise RuntimeError("sheet_id missing for api_private vendor")
                if not settings.google_service_account_json:
                    raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON not set")
                tab_names = (vendor.hints or {}).get("tab_names") or []
                if not tab_names:
                    raise RuntimeError("api_private requires hints.tab_names (list of tab names)")

                for tab_name in tab_names:
                    grid_resp = await asyncio.to_thread(
                        fetch_private_api,
                        sheet_id=vendor.sheet_id,
                        tab_name=tab_name,
                        service_account_json_path=settings.google_service_account_json,
                    )
                    count = _ingest_grid(
                        grid=grid_resp.grid,
                        vendor=vendor,
                        gid=None,
                        tab_name=tab_name,
                        db=db,
                        hints=vendor.hints,
                    )
                    _ingest_raw_grid(grid=grid_resp.grid, vendor=vendor, gid=None, tab_name=tab_name, db=db)
                    inserted += count
            else:
                raise RuntimeError(f"unknown access_mode={vendor.access_mode}")

        sync.last_success_at = _now()
        sync.last_row_count = inserted
        await db.commit()
        return {
            "vendor_id": vendor.vendor_id,
            "vendor_name": vendor.vendor_name,
            "inserted": inserted,
            "status": "ok",
            "started_at": started.isoformat(),
            "finished_at": _now().isoformat(),
        }
    except Exception as e:
        log.exception("refresh failed: vendor=%s", vendor.vendor_id)
        sync.last_error = str(e)
        await db.commit()
        return {
            "vendor_id": vendor.vendor_id,
            "vendor_name": vendor.vendor_name,
            "inserted": inserted,
            "status": "error",
            "error": str(e),
            "started_at": started.isoformat(),
            "finished_at": _now().isoformat(),
        }


async def refresh_all(*, db: AsyncSession, vendors: list[Vendor]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for v in vendors:
        results.append(await refresh_vendor(db=db, vendor=v))
    return results


async def get_vendor_syncs(*, db: AsyncSession) -> list[VendorSync]:
    rows = (await db.execute(select(VendorSync))).scalars().all()
    return list(rows)
