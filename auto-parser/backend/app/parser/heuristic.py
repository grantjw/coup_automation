from __future__ import annotations

import dataclasses
import re
from typing import Any

from app.text.normalize import normalize_korean_text


PRODUCT_KEYWORDS = ["상품", "품목", "제품명", "상품명", "item", "품명", "제품", "name"]
# Ordered by priority: prefer supply/wholesale price columns for B2B
PRICE_KEYWORDS_PRIORITY = ["현재공급가", "공급가", "단가", "현재가", "가격", "금액", "매입가", "판매가", "소비자가", "정가", "단위가", "krw"]
PRICE_KEYWORDS = PRICE_KEYWORDS_PRIORITY  # flat list for header-row scoring
OPTION_KEYWORDS = ["규격", "단위", "중량", "포장", "박스", "ea", "수량", "원산지", "사이즈", "옵션"]
# NOTE: "원" removed from PRICE_KEYWORDS — it matches "원산지" (origin) which is not price.


_NUM_RE = re.compile(r"(?P<num>\d[\d,]*)(?:\.\d+)?")
_KRW_HINT_RE = re.compile(r"(\d\s*원(?!산지)|krw)", re.IGNORECASE)


def _cell(s: Any) -> str:
    if s is None:
        return ""
    return str(s).strip()


def parse_price_value(price_raw: str | None) -> float | None:
    if not price_raw:
        return None
    s = str(price_raw)
    s_compact = s.replace(" ", "")
    nums = [m.group("num") for m in _NUM_RE.finditer(s_compact)]
    if not nums:
        return None
    try:
        # Prefer the largest numeric token (helps when rows contain counts + prices).
        val = max(float(x.replace(",", "")) for x in nums)
        # Guardrail: ignore tiny numbers unless there's an explicit currency hint.
        if val < 100 and not _KRW_HINT_RE.search(s):
            return None
        return val
    except Exception:
        return None


@dataclasses.dataclass
class HeaderDetection:
    header_row_idx: int | None
    score: float
    reasons: list[str]
    col_map: dict[str, int]  # product|price|option -> col idx


def detect_header(grid: list[list[str]], *, scan_rows: int = 50, hints: dict[str, Any] | None = None) -> HeaderDetection:
    """
    Heuristic:
    - score rows for keyword hits across cells
    - prefer rows with both product + (price or option)
    - prefer rows with many non-empty short-ish cells (header-like)
    """
    best = HeaderDetection(header_row_idx=None, score=0.0, reasons=["no header found"], col_map={})
    if not grid:
        return best

    preferred_product_names = set((hints or {}).get("known_product_column_names", []) or [])
    preferred_price_names = set((hints or {}).get("known_price_column_names", []) or [])

    for r in range(min(scan_rows, len(grid))):
        row = grid[r]
        norm_cells = [normalize_korean_text(_cell(c), drop_parens=False) for c in row]
        non_empty = [c for c in norm_cells if c]
        if not non_empty:
            continue

        prod_hits = 0
        price_hits = 0
        opt_hits = 0
        preferred_hits = 0

        for c in norm_cells:
            if not c:
                continue
            # Only count keyword hits in short cells (≤ 20 chars).
            # True header labels like "상품명", "가격" are short.
            # Long cells like "제품명 : 구운 카다이프..." are data, not headers.
            if len(c) <= 20:
                if any(k in c for k in PRODUCT_KEYWORDS):
                    prod_hits += 1
                if any(k in c for k in PRICE_KEYWORDS):
                    price_hits += 1
                if any(k in c for k in OPTION_KEYWORDS):
                    opt_hits += 1
                if c in preferred_product_names or c in preferred_price_names:
                    preferred_hits += 1

        density = len(non_empty) / max(1, len(row))
        # headers are often short tokens (not required, but helps)
        avg_len = sum(len(c) for c in non_empty) / max(1, len(non_empty))
        len_bonus = 1.0 if avg_len <= 10 else 0.0

        score = (
            prod_hits * 4.0
            + price_hits * 3.0
            + opt_hits * 2.0
            + preferred_hits * 2.0
            + density * 2.0
            + len_bonus
        )

        if prod_hits == 0:
            score *= 0.3
        if prod_hits > 0 and (price_hits > 0 or opt_hits > 0):
            score += 2.0

        # Penalize rows with very long cells — they're data, not headers
        if avg_len > 30:
            score *= 0.2

        # Minimum score threshold: a real header row should have at least a
        # product keyword hit (4 pts) or strong price+density signals.
        # Rows scoring below 3.0 are noise, not headers.
        if score >= 3.0 and score > best.score:
            best = HeaderDetection(
                header_row_idx=r,
                score=score,
                reasons=[
                    f"row={r}",
                    f"prod_hits={prod_hits}",
                    f"price_hits={price_hits}",
                    f"opt_hits={opt_hits}",
                    f"density={density:.2f}",
                    f"avg_len={avg_len:.1f}",
                ],
                col_map=_map_columns_from_header(norm_cells, hints=hints),
            )

    return best


def _map_columns_from_header(header_cells_norm: list[str], *, hints: dict[str, Any] | None = None) -> dict[str, int]:
    """Map column roles (product, price, option) from a header row."""
    hints = hints or {}
    known_prod = [normalize_korean_text(x) for x in (hints.get("known_product_column_names") or [])]
    known_price = [normalize_korean_text(x) for x in (hints.get("known_price_column_names") or [])]

    def find_first(matchers: list[str]) -> int | None:
        for i, c in enumerate(header_cells_norm):
            if not c:
                continue
            if any(m == c for m in matchers):
                return i
        return None

    # Exclusion set: columns that shouldn't be mapped as price even if they
    # contain a keyword substring (e.g., "원산지" contains "원" but isn't price)
    PRICE_EXCLUDE = ["원산지", "비고", "택배", "이전"]  # "이전공급가" = previous price

    # Exclusion set for product columns: image/thumbnail columns contain "상품" but aren't product names
    PRODUCT_EXCLUDE = ["이미지", "썸네일", "사진", "코드"]

    def find_by_keywords(keys: list[str], exclude: list[str] | None = None) -> int | None:
        exclude = exclude or []
        # First pass: try exact match (cell equals keyword)
        for k in keys:
            for i, c in enumerate(header_cells_norm):
                if not c:
                    continue
                if any(ex in c for ex in exclude):
                    continue
                if c == k:
                    return i
        # Second pass: substring match
        for i, c in enumerate(header_cells_norm):
            if not c:
                continue
            if any(ex in c for ex in exclude):
                continue
            if any(k in c for k in keys):
                return i
        return None

    def find_price_by_priority(keys_priority: list[str], exclude: list[str] | None = None) -> int | None:
        """Find the best price column by trying keywords in priority order."""
        exclude = exclude or []
        for kw in keys_priority:
            for i, c in enumerate(header_cells_norm):
                if not c:
                    continue
                if any(ex in c for ex in exclude):
                    continue
                if kw in c:
                    return i
        return None

    product_idx = find_first(known_prod) or find_by_keywords(PRODUCT_KEYWORDS, exclude=PRODUCT_EXCLUDE)
    price_idx = find_first(known_price) or find_price_by_priority(PRICE_KEYWORDS_PRIORITY, exclude=PRICE_EXCLUDE)
    option_idx = find_by_keywords(OPTION_KEYWORDS)

    col_map: dict[str, int] = {}
    if product_idx is not None:
        col_map["product"] = product_idx
    if price_idx is not None:
        col_map["price"] = price_idx
    if option_idx is not None:
        col_map["option"] = option_idx
    return col_map


@dataclasses.dataclass
class ExtractedRow:
    source_row_idx: int  # 0-based index in the original grid
    product_name_raw: str
    option_raw: str | None
    price_raw: str | None
    price_value: float | None
    raw_row: dict[str, Any]


@dataclasses.dataclass
class ParseResult:
    header: HeaderDetection
    extracted: list[ExtractedRow]
    reasons: list[str]


def _is_true_header_row(cells: list[str], original_header: HeaderDetection) -> bool:
    """
    Check if a row is truly a repeated header, not just a data row that happens
    to contain some keywords.  A true header row must:
    - Have many short, keyword-only cells (headers are labels, not product descriptions)
    - Match the structure of the original detected header
    """
    norm = [normalize_korean_text(c, drop_parens=False) for c in cells]
    non_empty = [c for c in norm if c]
    if not non_empty:
        return False

    kw_hits = 0
    kw_exact = 0  # cells that ARE a keyword (short label), not just contain one
    for c in non_empty:
        has_kw = any(k in c for k in PRODUCT_KEYWORDS + PRICE_KEYWORDS + OPTION_KEYWORDS)
        if has_kw:
            kw_hits += 1
            # A true header cell is typically short (≤ 15 chars) — just a label
            if len(c) <= 15:
                kw_exact += 1

    # Require: many keyword-only short cells (≥ 4 exact keyword matches),
    # AND a high density of keyword cells relative to non-empty cells.
    if kw_exact >= 4 and kw_exact / max(1, len(non_empty)) >= 0.4:
        return True

    return False


def extract_rows(
    grid: list[list[str]],
    *,
    header: HeaderDetection,
    max_consecutive_blanks: int = 50,  # generous: vendor sheets often have big gaps between sections
    max_rows: int = 10000,
) -> ParseResult:
    extracted: list[ExtractedRow] = []
    reasons: list[str] = []
    if not grid:
        return ParseResult(header=header, extracted=[], reasons=["empty grid"])

    start = (header.header_row_idx + 1) if header.header_row_idx is not None else 0

    product_col = header.col_map.get("product")
    price_col = header.col_map.get("price")
    option_col = header.col_map.get("option")

    consecutive_blanks = 0
    for r in range(start, min(len(grid), start + max_rows)):
        row = grid[r]
        cells = [_cell(c) for c in row]
        if not any(cells):
            consecutive_blanks += 1
            if consecutive_blanks >= max_consecutive_blanks:
                reasons.append(f"terminate: {consecutive_blanks} consecutive blank rows at r={r}")
                break
            continue
        consecutive_blanks = 0

        # Only stop for a truly repeated header row (strict check).
        # Many vendor sheets have multiple product sections under one header —
        # data rows often contain keywords like "포장", "원산지" as values, not as labels.
        if header.header_row_idx is not None and _is_true_header_row(cells, header):
            reasons.append(f"note: possible repeated header at r={r} (skipping, continuing extraction)")
            continue  # Skip the repeated header but keep going

        product = cells[product_col] if product_col is not None and product_col < len(cells) else ""

        # Fallback product: left-most non-empty cell
        if not product:
            for c in cells:
                if c:
                    product = c
                    break

        # Fallback price: prefer explicit currency hints. (Otherwise, weights/counts get mis-read as prices.)
        price_raw = cells[price_col] if price_col is not None and price_col < len(cells) else None
        if price_raw and product and normalize_korean_text(price_raw) == normalize_korean_text(product) and not _KRW_HINT_RE.search(price_raw):
            # Header mis-detection sometimes maps price column == product column on announcement sheets.
            price_raw = None
        if not price_raw:
            for c in cells:
                if not c or c == product:
                    continue
                # Skip cells that look like phone numbers
                if re.search(r"01[0-9]-\d{3,4}-\d{4}", c):
                    continue
                if _KRW_HINT_RE.search(c):
                    price_raw = c
                    break
        # Numeric fallback: when no price column is mapped (no header), find the
        # cell with the highest parsed value (prices > spec numbers like "500g").
        # Skip the product cell and ignore phone-number-like patterns.
        price_found_by_numeric_fallback = False
        if not price_raw and price_col is None:
            best_price_cell = None
            best_price_val = 0.0
            for c in cells:
                if not c or c == product:
                    continue
                # Skip cells that look like phone numbers
                if re.search(r"01[0-9]-\d{3,4}-\d{4}", c):
                    continue
                pv = parse_price_value(c)
                if pv is not None and pv >= 100 and pv > best_price_val:
                    best_price_val = pv
                    best_price_cell = c
            if best_price_cell:
                price_raw = best_price_cell
                price_found_by_numeric_fallback = True

        option_raw = cells[option_col] if option_col is not None and option_col < len(cells) else None

        if not product:
            continue

        extracted.append(
            ExtractedRow(
                source_row_idx=r,
                product_name_raw=product,
                option_raw=option_raw or None,
                price_raw=price_raw or None,
                price_value=(
                    parse_price_value(price_raw)
                    if (price_raw and (price_col is not None or price_found_by_numeric_fallback or _KRW_HINT_RE.search(price_raw)))
                    else None
                ),
                raw_row={"cells": cells},
            )
        )

    if not extracted:
        reasons.append("no extracted rows (after filtering blanks/product fallback)")
    return ParseResult(header=header, extracted=extracted, reasons=reasons)

