"""Smoke test for Coupang second-pass product page scraping."""

import asyncio
import pytest
from src.coupang_search_scraper import scrape_coupang_search
from src.coupang_product_scraper import scrape_product_details


@pytest.mark.asyncio
async def test_coupang_product_detail():
    """Verify we can visit product pages and extract badge data."""
    keywords = [{"rank": 1, "keyword": "사과"}]
    search_results = await scrape_coupang_search(keywords, keyword_limit=1)

    assert len(search_results) > 0, "Need search results to test product pages"

    test_urls = [
        {"product_url": r["product_url"], "keyword": r["keyword"],
         "keyword_rank": r["keyword_rank"]}
        for r in search_results[:5]
        if r["product_url"]
    ]

    assert len(test_urls) > 0, "Need at least 1 product URL to test"

    results = await scrape_product_details(test_urls)

    assert len(results) > 0, "Should get results for at least 1 product"

    for r in results:
        assert "product_url" in r
        assert "has_purchase_badge" in r
        assert "purchase_count" in r
        assert r["has_purchase_badge"] in (-1, 0, 1)
        if r["has_purchase_badge"] == 1:
            assert r["purchase_count"] > 0

    print(f"\nVisited {len(results)} product pages:")
    for r in results:
        badge = "YES" if r["has_purchase_badge"] == 1 else "NO"
        count = r["purchase_count"]
        print(f"  Badge: {badge}, Count: {count}, URL: {r['product_url'][:60]}...")
