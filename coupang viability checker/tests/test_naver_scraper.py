"""Smoke test for Naver DataLab keyword scraping."""

import asyncio
import pytest
from src.naver_scraper import scrape_naver_keywords


@pytest.mark.asyncio
async def test_naver_keyword_extraction():
    """Verify we can extract at least some keywords from Naver DataLab."""
    keywords = await scrape_naver_keywords(top_n=20)

    assert len(keywords) > 0, "Should extract at least 1 keyword"

    first = keywords[0]
    assert "rank" in first
    assert "keyword" in first
    assert "scraped_at" in first

    assert isinstance(first["rank"], int)
    assert len(first["keyword"]) > 0
    assert first["rank"] >= 1

    # Keywords should be Korean text
    for kw in keywords[:5]:
        has_korean = any("\uac00" <= c <= "\ud7a3" for c in kw["keyword"])
        assert has_korean, f"Keyword '{kw['keyword']}' should contain Korean characters"

    print(f"\nExtracted {len(keywords)} keywords. First 10:")
    for kw in keywords[:10]:
        print(f"  #{kw['rank']}: {kw['keyword']}")
