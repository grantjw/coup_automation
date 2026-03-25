# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Coupang viability checker — a three-stage scraping pipeline that evaluates fruit product competitiveness on Coupang by collecting search rankings from Naver DataLab and product metrics from Coupang.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt
playwright install chromium

# Run modes
python -m src.main --mode test                     # 10 keywords (quick validation)
python -m src.main --mode full                     # Full 300-keyword pipeline
python -m src.main --mode full --keyword-limit 50  # Custom limit
python -m src.main --mode naver_only               # Just Naver keyword scraping
python -m src.main --mode coupang_first_pass       # Just Coupang search results
python -m src.main --mode coupang_second_pass      # Just Coupang product pages

# Monitor progress (separate terminal)
python monitor.py

# Tests
pytest tests/test_naver_scraper.py -v
pytest tests/test_coupang_search.py -v
pytest tests/test_coupang_product.py -v
pytest tests/test_integration.py -v
```

## Architecture

The pipeline runs three sequential stages, each with different browser automation:

**Stage 1 — Naver DataLab** (`naver_scraper.py`, Playwright async/headless): Navigates category tree (식품 → 농산물 → 과일), clicks "조회하기", extracts up to 500 keywords across 25 paginated pages.

**Stage 2 — Coupang Search** (`coupang_search_scraper.py`, undetected-chromedriver/Selenium): For each keyword, clears cookies (incognito-like), searches Coupang, extracts product title/reviews/rating/URL from search results page. Never clicks into products — only reads DOM. Single worker.

**Stage 3 — Coupang Products** (`coupang_product_scraper.py`, undetected-chromedriver/Selenium): Visits each stored product URL in batches of 25 (fresh driver per batch) using 2 parallel browser workers to extract the "한달간 XXX명 구매했어요" purchase badge.

All stages save incrementally to both CSV and SQLite via `storage.py`. Resume works via SQLite queries (stage 2) and checkpoint JSON (stage 3).

### Multi-worker coordination (Stage 3)

Two workers share the same IP, so block recovery (WiFi reset) is system-wide. Coordination uses:
- `_pause_event` (threading.Event) — cleared = all workers pause, set = proceed
- `_wifi_reset_lock` — ensures only one WiFi reset at a time; other workers wait
- `_rate_lock` + `MIN_INTER_REQUEST_GAP` (10s) — global rate limiter caps aggregate rate at ~6 req/min across all workers

When any worker detects a block, it clears `_pause_event` (pausing all workers), performs WiFi reset + 10-min cooldown, then sets the event to resume everyone.

## Critical: Coupang requires undetected-chromedriver

Coupang uses Akamai CDN which blocks Playwright, curl, requests, and cloudscraper. Only `undetected-chromedriver` bypasses detection. It must run headed (not headless). Naver works fine with headless Playwright.

## Coupang DOM selectors (CSS Modules, verified 2026-02-21)

Coupang uses CSS Modules with hash suffixes — selectors use partial match (`class*=`):
- Product item: `li[class*="ProductUnit_productUnit"]`
- Title: `div[class*="ProductUnit_productNameV2"]`
- Rating score: `div[aria-label]` inside `div[class*="ProductRating_productRating"]` (aria-label holds numeric rating)
- Review count: parenthesized number `(123)` in rating area `.text`
- Ad badge: `div[class*="AdMark_adMark"]`
- Purchase badge: regex `한\s*달간\s*([\d,]+)\s*(?:명\s*이상\s*)?구매` on page text/HTML

## Naver DataLab selectors

- Category dropdowns: `div.set_period.category > div.select > span.select_btn`
- Category options: `a.option[data-cid]` (식품 = `50000006`)
- Keyword list: `ul.rank_top1000_list > li > a.link_text > span.rank_top1000_num`
- Pagination: `div.top1000_btn_area`, page info in `span.page_info` (format "1/25")

## Output

All output goes to `data/`: `naver_keywords.csv`, `coupang_search_results.csv`, `coupang_product_details.csv`, `coupang_combined.csv`, `viability.db` (SQLite). CSVs use utf-8-sig BOM for Excel. Logs and debug HTML dumps go to `logs/`. Checkpoint state in `checkpoints/progress.json`.
