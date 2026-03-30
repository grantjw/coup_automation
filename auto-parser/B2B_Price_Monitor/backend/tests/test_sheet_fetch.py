#!/usr/bin/env python3
"""
Test the multi-field Google Sheets fetcher against a real sheet.

Sheet: 제주 천혜향 price list
URL: https://docs.google.com/spreadsheets/d/13HmQKuZ5BHm8Dhnax4ZYRKvGwNllfrP-hqKqLvIvdg4/edit?gid=1960397717
Fields:
  - item_name: J114:J141 (product names)
  - size: H114:H141 (weight/size)
  - price: expected 28 prices

Run: cd backend && python -m tests.test_sheet_fetch
"""
import asyncio
import json
import sys
import os

# Add parent dir to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.fetchers.sheets import (
    clean_text,
    discover_from_ranges,
    fetch_grid_preview,
    fetch_multi_field,
    fetch_multi_field_with_validation,
    parse_price,
    parse_price_numeric,
)

SHEET_URL = "https://docs.google.com/spreadsheets/d/13HmQKuZ5BHm8Dhnax4ZYRKvGwNllfrP-hqKqLvIvdg4/edit?gid=1960397717#gid=1960397717"

EXPECTED_PRICES = [
    "9,500", "12,700", "19,400", "34,900",
    "10,000", "13,500", "20,800", "37,600",
    "10,800", "14,800", "23,000", "42,100",
    "11,600", "16,100", "25,300", "46,600",
    "21,000", "32,000", "23,500", "34,500",
    "8,700", "11,400", "17,200", "30,400",
    "8,200", "10,600", "15,800", "27,700",
]


async def test_discover_from_ranges():
    """Test multi-field discovery with item_name + size + price."""
    print("=" * 60)
    print("TEST: discover_from_ranges")
    print("=" * 60)

    field_ranges = [
        {"name": "item_name", "range": "J114:J141"},
        {"name": "size", "range": "H114:H141"},
    ]

    items = await discover_from_ranges(
        sheet_url=SHEET_URL,
        field_ranges=field_ranges,
    )

    print(f"\nDiscovered {len(items)} items:")
    print(f"{'#':<4} {'Item Name':<40} {'Size':<10}")
    print("-" * 60)

    for i, item in enumerate(items):
        print(f"{i+1:<4} {item.get('item_name', ''):<40} {item.get('size', ''):<10}")

    print(f"\nPer-row field references for item #1:")
    if items:
        for f in items[0].get("_fields", []):
            print(f"  {f['name']}: {f['cell']}")

    assert len(items) == 28, f"Expected 28 items, got {len(items)}"
    print("\n✅ PASS: Got 28 items")
    return items


async def test_multi_field_fetch_single_item():
    """Test fetching a single item with multi-field."""
    print("\n" + "=" * 60)
    print("TEST: fetch_multi_field (single item)")
    print("=" * 60)

    fields = [
        {"name": "item_name", "cell": "J114"},
        {"name": "size", "cell": "H114"},
    ]

    values = await fetch_multi_field(
        sheet_url=SHEET_URL,
        fields=fields,
    )

    print(f"\nFetched values:")
    for k, v in values.items():
        print(f"  {k}: {v}")

    assert values.get("item_name"), "item_name should not be empty"
    print("\n✅ PASS: Got field values")
    return values


async def test_validation():
    """Test field validation — check that expected values match."""
    print("\n" + "=" * 60)
    print("TEST: fetch_multi_field_with_validation")
    print("=" * 60)

    fields = [
        {"name": "item_name", "cell": "J114"},
        {"name": "size", "cell": "H114"},
    ]

    # First fetch to get actual values
    values = await fetch_multi_field(sheet_url=SHEET_URL, fields=fields)

    # Now validate with correct expected values — should pass
    _, warnings = await fetch_multi_field_with_validation(
        sheet_url=SHEET_URL,
        fields=fields,
        expected_values={"item_name": values["item_name"], "size": values["size"]},
    )
    print(f"\nValidation with correct values: {len(warnings)} warnings")
    assert len(warnings) == 0, f"Expected 0 warnings, got {warnings}"
    print("✅ PASS: No warnings with correct expected values")

    # Validate with wrong expected values — should warn
    _, warnings = await fetch_multi_field_with_validation(
        sheet_url=SHEET_URL,
        fields=fields,
        expected_values={"item_name": "WRONG_NAME", "size": "WRONG_SIZE"},
    )
    print(f"\nValidation with wrong values: {len(warnings)} warnings")
    for w in warnings:
        print(f"  ⚠ {w}")
    assert len(warnings) > 0, "Expected warnings for wrong values"
    print("✅ PASS: Got warnings for mismatched values")


async def test_grid_preview():
    """Test grid preview for the cell-selector UI."""
    print("\n" + "=" * 60)
    print("TEST: fetch_grid_preview")
    print("=" * 60)

    result = await fetch_grid_preview(
        sheet_url=SHEET_URL,
        range_hint="H110:K120",
    )

    print(f"\nGrid preview ({len(result['rows'])} rows):")
    print(f"Start: col={result['start_col']}, row={result['start_row']}")
    for i, row in enumerate(result["rows"][:10]):
        print(f"  Row {result['start_row'] + i}: {row}")

    assert len(result["rows"]) > 0, "Grid should have rows"
    print("\n✅ PASS: Got grid preview data")


async def test_nlp_cleaning():
    """Test text cleaning and price parsing."""
    print("\n" + "=" * 60)
    print("TEST: NLP cleaning functions")
    print("=" * 60)

    # Test clean_text
    assert clean_text("  hello  world  ") == "hello world"
    assert clean_text("천혜향　중소과") == "천혜향 중소과"  # fullwidth space
    print("✅ clean_text works")

    # Test parse_price
    assert parse_price("￦9,500") == "9,500"
    assert parse_price("₩ 12,700") == "12,700"
    assert parse_price("9500") == "9500"
    assert parse_price("  34,900원  ") == "34,900"
    print("✅ parse_price works")

    # Test parse_price_numeric
    assert parse_price_numeric("9,500") == 9500.0
    assert parse_price_numeric("₩12,700") == 12700.0
    assert parse_price_numeric("") is None
    print("✅ parse_price_numeric works")


async def main():
    print("🧪 Google Sheets Multi-Field Fetcher Tests")
    print(f"Sheet URL: {SHEET_URL}\n")

    await test_nlp_cleaning()
    await test_grid_preview()
    items = await test_discover_from_ranges()
    await test_multi_field_fetch_single_item()
    await test_validation()

    print("\n" + "=" * 60)
    print("🎉 ALL TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
