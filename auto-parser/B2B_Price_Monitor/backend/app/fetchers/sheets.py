"""
Google Sheets price fetcher for public sheets.
Uses the Google Visualization API (gviz) to fetch specific cell ranges.

Supports:
1. Legacy single-range fetch (cell_range with 2 columns)
2. Multi-field fetch (dynamic field definitions with validation)
3. Sheet grid preview for the cell-selector UI
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import unicodedata

import httpx

log = logging.getLogger(__name__)

_GID_RE = re.compile(r"gid=(\d+)")
_PRICE_RE = re.compile(r"[\d,]+(?:\.\d+)?")
_CURRENCY_RE = re.compile(r"[￦₩\$€¥£]")
_COL_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# --- Helpers ---

def _parse_sheet_id(url: str) -> str:
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError(f"Cannot extract sheet ID from URL: {url}")
    return m.group(1)


def _parse_gid_from_url(url: str) -> int | None:
    m = re.search(r"gid=(\d+)", url)
    return int(m.group(1)) if m else None


def _col_to_index(col: str) -> int:
    """Convert column letter(s) to 0-based index. A=0, B=1, Z=25, AA=26."""
    result = 0
    for c in col.upper():
        result = result * 26 + (ord(c) - ord('A') + 1)
    return result - 1


def _index_to_col(idx: int) -> str:
    """Convert 0-based index to column letter(s). 0=A, 25=Z, 26=AA."""
    result = ""
    idx += 1
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        result = chr(65 + rem) + result
    return result


def _parse_range(cell_range: str) -> tuple[str, int, str, int]:
    """Parse 'H114:H141' into (col_start, row_start, col_end, row_end)."""
    m = re.match(r"([A-Za-z]+)(\d+):([A-Za-z]+)(\d+)", cell_range.strip())
    if not m:
        # Single cell like "H114"
        m2 = re.match(r"([A-Za-z]+)(\d+)", cell_range.strip())
        if m2:
            return m2.group(1).upper(), int(m2.group(2)), m2.group(1).upper(), int(m2.group(2))
        raise ValueError(f"Invalid cell range: {cell_range}")
    return m.group(1).upper(), int(m.group(2)), m.group(3).upper(), int(m.group(4))


def _single_cell_ref(col: str, row: int) -> str:
    """Build a single cell reference like 'J114'."""
    return f"{col}{row}"


async def _discover_gids(sheet_id: str, client: httpx.AsyncClient) -> list[int]:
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
    if gid is not None:
        return gid
    if sheet_index is not None:
        gids = await _discover_gids(sheet_id, client)
        if sheet_index < len(gids):
            return gids[sheet_index]
        raise RuntimeError(f"Sheet index {sheet_index} out of range. Found {len(gids)} tabs: {gids}")
    return 0


def _split_csv_line(line: str) -> list[str]:
    reader = csv.reader(io.StringIO(line))
    for row in reader:
        return list(row)
    return []


def _parse_csv_text(text: str) -> list[list[str]]:
    """Parse CSV text into a 2D list of strings."""
    rows = []
    for row in csv.reader(io.StringIO(text)):
        rows.append(list(row))
    return rows


# --- NLP Text Cleaning ---

def clean_text(s: str) -> str:
    """Normalize and clean scraped text."""
    if not s:
        return ""
    # Unicode normalize (NFKC for Korean compatibility)
    s = unicodedata.normalize("NFKC", s)
    # Strip whitespace
    s = s.strip()
    # Collapse multiple spaces
    s = re.sub(r"\s+", " ", s)
    return s


def parse_price(s: str) -> str:
    """Extract and clean a price value from text.
    Returns the cleaned price string (e.g., '9,500') or empty string.
    """
    if not s:
        return ""
    s = clean_text(s)
    # Remove currency symbols
    s = _CURRENCY_RE.sub("", s)
    s = s.strip()
    # Find the price pattern (digits with commas, optional decimal)
    m = _PRICE_RE.search(s)
    if m:
        return m.group(0)
    return s


def parse_price_numeric(s: str) -> float | None:
    """Parse a price string to a numeric value."""
    cleaned = parse_price(s)
    if not cleaned:
        return None
    try:
        return float(cleaned.replace(",", ""))
    except ValueError:
        return None


# --- Core Fetch Functions ---

async def _fetch_range_raw(sheet_id: str, gid: int, cell_range: str, client: httpx.AsyncClient) -> str:
    """Fetch raw CSV text for a cell range via gviz."""
    gviz_url = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq"
        f"?tqx=out:csv&gid={gid}&range={cell_range}"
    )
    log.info("sheets: fetching %s", gviz_url)
    resp = await client.get(gviz_url)
    resp.raise_for_status()
    text = resp.text.strip()
    if text.startswith("{"):
        raise RuntimeError(f"Google Sheets API error: {text[:300]}")
    return text


async def _fetch_range_values(sheet_id: str, gid: int, cell_range: str, client: httpx.AsyncClient) -> list[str]:
    """Fetch a cell range and return a flat list of values (one per row, first column)."""
    text = await _fetch_range_raw(sheet_id, gid, cell_range, client)
    rows = _parse_csv_text(text)
    # Return first column of each row
    return [clean_text(row[0]) if row else "" for row in rows]


async def _fetch_single_cell(sheet_id: str, gid: int, cell_ref: str, client: httpx.AsyncClient) -> str:
    """Fetch a single cell value."""
    values = await _fetch_range_values(sheet_id, gid, cell_ref, client)
    return values[0] if values else ""


# --- Legacy fetch (backward compat) ---

async def fetch_price(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    cell_range: str,
) -> tuple[str, str]:
    """Legacy: fetch item name and price from a 2-column range."""
    sheet_id = _parse_sheet_id(sheet_url)
    url_gid = _parse_gid_from_url(sheet_url)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        gid = await _resolve_gid(sheet_id, gid=url_gid, sheet_index=sheet_index, client=client)
        text = await _fetch_range_raw(sheet_id, gid, cell_range, client)

    lines = text.strip().split("\n")
    if not lines:
        raise RuntimeError("Empty response from Google Sheets")

    cells = _split_csv_line(lines[0])
    if len(cells) < 2:
        raise RuntimeError(f"Expected at least 2 columns, got {len(cells)}: {cells}")

    item_name = clean_text(cells[0])
    price = parse_price(cells[1])

    if not price:
        raise RuntimeError(f"Price cell is empty for item '{item_name}'")

    return item_name, price


# --- Multi-field fetch ---

async def fetch_multi_field(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    fields: list[dict],  # [{"name": "item_name", "cell": "J114"}, {"name": "price", "cell": "K114"}]
) -> dict[str, str]:
    """Fetch multiple fields for a single item. Returns {field_name: value}."""
    sheet_id = _parse_sheet_id(sheet_url)
    url_gid = _parse_gid_from_url(sheet_url)

    result = {}
    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        gid = await _resolve_gid(sheet_id, gid=url_gid, sheet_index=sheet_index, client=client)
        for field in fields:
            val = await _fetch_single_cell(sheet_id, gid, field["cell"], client)
            if field["name"] == "price":
                val = parse_price(val)
            else:
                val = clean_text(val)
            result[field["name"]] = val

    return result


async def fetch_multi_field_with_validation(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    fields: list[dict],
    expected_values: dict[str, str] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """
    Fetch multiple fields and validate non-price fields against expected values.
    Returns (values_dict, list_of_warnings).
    """
    values = await fetch_multi_field(
        sheet_url=sheet_url, sheet_index=sheet_index, fields=fields
    )

    warnings: list[str] = []
    if expected_values:
        for field_name, expected in expected_values.items():
            if field_name == "price":
                continue
            actual = values.get(field_name, "")
            if actual and expected and actual.lower() != expected.lower():
                warnings.append(
                    f"Field '{field_name}' changed: expected '{expected}', got '{actual}'"
                )

    return values, warnings


# --- Discovery: expand ranges into items ---

async def discover_from_ranges(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    field_ranges: list[dict],  # [{"name": "item_name", "range": "J114:J141"}, ...]
) -> list[dict]:
    """
    Fetch multiple field ranges and zip them into a list of item dicts.
    Each range must have the same number of rows.
    Returns: [{"item_name": "...", "size": "...", "price": "...", "_row": 114, "_fields": [...]}, ...]
    """
    sheet_id = _parse_sheet_id(sheet_url)
    url_gid = _parse_gid_from_url(sheet_url)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        gid = await _resolve_gid(sheet_id, gid=url_gid, sheet_index=sheet_index, client=client)

        field_values: dict[str, list[str]] = {}
        field_meta: dict[str, tuple[str, int, str, int]] = {}  # name -> (col_start, row_start, col_end, row_end)

        for field in field_ranges:
            col_s, row_s, col_e, row_e = _parse_range(field["range"])
            field_meta[field["name"]] = (col_s, row_s, col_e, row_e)
            values = await _fetch_range_values(sheet_id, gid, field["range"], client)
            if field["name"] == "price":
                values = [parse_price(v) for v in values]
            else:
                values = [clean_text(v) for v in values]
            field_values[field["name"]] = values

    # Validate all fields have same length
    lengths = {name: len(vals) for name, vals in field_values.items()}
    max_len = max(lengths.values()) if lengths else 0

    # Pad shorter lists with empty strings
    for name in field_values:
        while len(field_values[name]) < max_len:
            field_values[name].append("")

    # Zip into items
    items = []
    for i in range(max_len):
        item: dict = {}
        per_row_fields: list[dict] = []

        for field in field_ranges:
            name = field["name"]
            item[name] = field_values[name][i]

            # Build per-row cell references for individual tracking
            meta = field_meta[name]
            col_s, row_s, col_e, row_e = meta
            row_num = row_s + i
            cell_ref = _single_cell_ref(col_s, row_num)
            per_row_fields.append({"name": name, "cell": cell_ref})

        item["_row"] = field_meta[field_ranges[0]["name"]][1] + i
        item["_fields"] = per_row_fields
        items.append(item)

    return items


# --- Grid preview for UI ---

async def fetch_grid_preview(
    *,
    sheet_url: str,
    sheet_index: int | None = None,
    range_hint: str = "A1:Z100",
) -> dict:
    """
    Fetch a broad range of the sheet for the cell-selector UI.
    Returns: {"rows": [[cell_value, ...], ...], "start_row": 1, "start_col": "A"}
    """
    sheet_id = _parse_sheet_id(sheet_url)
    url_gid = _parse_gid_from_url(sheet_url)

    async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
        gid = await _resolve_gid(sheet_id, gid=url_gid, sheet_index=sheet_index, client=client)
        text = await _fetch_range_raw(sheet_id, gid, range_hint, client)

    rows = _parse_csv_text(text)

    # Parse start position from range_hint
    col_s, row_s, _, _ = _parse_range(range_hint)

    return {
        "rows": rows,
        "start_row": row_s,
        "start_col": col_s,
    }
