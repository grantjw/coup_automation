"""
Google Sheets price fetcher for public sheets.
Uses the Google Visualization API (gviz) to fetch specific cell ranges.

Supports two modes for identifying the sheet tab:
1. By gid (numeric tab ID) — most reliable
2. By sheet_index (0-based position) — discovers gids first, then uses the Nth one
"""
from __future__ import annotations

import csv
import io
import logging
import re

import httpx

log = logging.getLogger(__name__)

_GID_RE = re.compile(r"gid=(\d+)")


def _parse_sheet_id(url: str) -> str:
    """Extract the spreadsheet ID from a Google Sheets URL."""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError(f"Cannot extract sheet ID from URL: {url}")
    return m.group(1)


def _parse_gid_from_url(url: str) -> int | None:
    """Extract the gid from a Google Sheets URL."""
    m = re.search(r"gid=(\d+)", url)
    return int(m.group(1)) if m else None


async def _discover_gids(sheet_id: str, client: httpx.AsyncClient) -> list[int]:
    """Discover all tab gids via /htmlview page."""
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/htmlview"
    try:
        r = await client.get(url, follow_redirects=True, timeout=30)
        if r.status_code == 200:
            return sorted(set(int(m.group(1)) for m in _GID_RE.finditer(r.text)))
    except Exception as e:
        log.warning("sheets: gid discovery failed: %s", e)
    return []


async def _resolve_gid(
    sheet_id: str, *, gid: int | None, sheet_index: int | None, client: httpx.AsyncClient
) -> int:
    """Resolve to a concrete gid."""
    if gid is not None:
        return gid

    if sheet_index is not None:
        gids = await _discover_gids(sheet_id, client)
        if sheet_index < len(gids):
            resolved = gids[sheet_index]
            log.info("sheets: resolved sheet_index=%d to gid=%d (from %d tabs)", sheet_index, resolved, len(gids))
            return resolved
        raise RuntimeError(
            f"Sheet index {sheet_index} out of range. Found {len(gids)} tabs: {gids}"
        )

    return 0  # default: first sheet


def _split_csv_line(line: str) -> list[str]:
    """Split a CSV line handling quoted fields."""
    reader = csv.reader(io.StringIO(line))
    for row in reader:
        return list(row)
    return []


async def fetch_price(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    cell_range: str,
) -> tuple[str, str]:
    """
    Fetch item name and price from a public Google Sheet.
    Returns (item_name, price) from the specified cell range.

    Expects cell_range like "E434:F434" where first col = item name, second col = price.
    """
    sheet_id = _parse_sheet_id(sheet_url)
    url_gid = _parse_gid_from_url(sheet_url)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        gid = await _resolve_gid(sheet_id, gid=url_gid, sheet_index=sheet_index, client=client)

        gviz_url = (
            f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq"
            f"?tqx=out:csv&gid={gid}&range={cell_range}"
        )
        log.info("sheets: fetching %s", gviz_url)

        resp = await client.get(gviz_url)
        resp.raise_for_status()

    text = resp.text.strip()
    log.info("sheets: raw response: %s", text[:200])

    # Check for gviz error response (JSON)
    if text.startswith("{"):
        raise RuntimeError(f"Google Sheets API error: {text[:300]}")

    lines = text.strip().split("\n")
    if not lines:
        raise RuntimeError("Empty response from Google Sheets")

    cells = _split_csv_line(lines[0])
    if len(cells) < 2:
        raise RuntimeError(f"Expected at least 2 columns, got {len(cells)}: {cells}")

    item_name = cells[0].strip()
    price = cells[1].strip()

    if not price:
        raise RuntimeError(f"Price cell is empty for item '{item_name}'")

    log.info("sheets: item='%s', price='%s'", item_name, price)
    return item_name, price
