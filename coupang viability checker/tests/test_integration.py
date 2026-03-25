"""End-to-end integration test with a few keywords."""

import asyncio
import os
import pytest

from src.config import (
    NAVER_KEYWORDS_CSV,
    COUPANG_SEARCH_CSV,
    COUPANG_COMBINED_CSV,
    SQLITE_DB,
)
from src.main import main


@pytest.mark.asyncio
async def test_full_pipeline():
    """Run the complete pipeline with 3 keywords and verify outputs."""
    await main(mode="test", keyword_limit=3)

    import pandas as pd
    import sqlite3

    # Verify Naver keywords
    assert os.path.exists(NAVER_KEYWORDS_CSV)
    naver_df = pd.read_csv(NAVER_KEYWORDS_CSV)
    assert len(naver_df) > 0
    assert "rank" in naver_df.columns
    assert "keyword" in naver_df.columns
    print(f"\nNaver keywords: {len(naver_df)} rows")

    # Verify search results
    assert os.path.exists(COUPANG_SEARCH_CSV)
    search_df = pd.read_csv(COUPANG_SEARCH_CSV)
    assert len(search_df) > 0
    for col in ["keyword", "product_title", "review_count", "review_score", "product_url"]:
        assert col in search_df.columns
    print(f"Search results: {len(search_df)} rows")

    # Verify combined output
    assert os.path.exists(COUPANG_COMBINED_CSV)
    combined_df = pd.read_csv(COUPANG_COMBINED_CSV)
    assert len(combined_df) > 0
    assert "has_purchase_badge" in combined_df.columns
    assert "purchase_count" in combined_df.columns
    print(f"Combined results: {len(combined_df)} rows")

    # Verify SQLite
    assert os.path.exists(SQLITE_DB)
    conn = sqlite3.connect(SQLITE_DB)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM naver_keywords")
    assert c.fetchone()[0] > 0
    c.execute("SELECT COUNT(*) FROM coupang_products")
    assert c.fetchone()[0] > 0
    conn.close()

    print("Integration test PASSED!")
