"""Smoke test for Coupang first-pass search scraping."""

import asyncio
import pytest
from src.coupang_search_scraper import scrape_coupang_search


TEST_KEYWORDS = [
    {"rank": 1, "keyword": "사과"},
    {"rank": 2, "keyword": "딸기"},
    {"rank": 3, "keyword": "바나나"},
]


@pytest.mark.asyncio
async def test_coupang_search_single_keyword():
    """Verify we can scrape search results for a single keyword."""
    keywords = [TEST_KEYWORDS[0]]
    results = await scrape_coupang_search(keywords, keyword_limit=1)

    assert len(results) > 0, "Should find at least 1 product for '사과'"

    first = results[0]
    required_fields = [
        "keyword", "keyword_rank", "product_position", "product_title",
        "review_count", "review_score", "product_url", "is_ad", "scraped_at",
    ]
    for field in required_fields:
        assert field in first, f"Product should have '{field}' field"

    assert first["keyword"] == "사과"
    assert first["keyword_rank"] == 1
    assert first["product_position"] >= 1
    assert len(first["product_title"]) > 0
    assert first["review_count"] >= 0
    assert 0.0 <= first["review_score"] <= 5.0
    assert first["product_url"].startswith("http")
    assert first["is_ad"] in (0, 1)

    print(f"\nFound {len(results)} products for '사과'. First 5:")
    for p in results[:5]:
        print(
            f"  #{p['product_position']}: {p['product_title'][:50]} "
            f"(reviews: {p['review_count']}, score: {p['review_score']}, "
            f"ad: {p['is_ad']})"
        )
