"""CLI orchestrator for the Coupang viability checker pipeline.

Usage:
    python -m src.main --mode test          # Top 10 keywords (validation)
    python -m src.main --mode naver_only    # Just Naver keyword scraping
    python -m src.main --mode coupang_first_pass   # Just search results
    python -m src.main --mode coupang_second_pass  # Just product pages
    python -m src.main --mode full          # Complete pipeline (300 keywords)
    python -m src.main --mode full --keyword-limit 50  # Custom limit
"""

import argparse
import asyncio
import os
import signal

from src.config import (
    TOP_N_KEYWORDS_NAVER,
    TOP_N_KEYWORDS_COUPANG,
    TEST_KEYWORD_COUNT,
    DATA_DIR,
    CHECKPOINT_DIR,
    LOG_DIR,
)
from src.utils import setup_logging
from src.storage import init_database, load_keywords_csv, save_combined_csv
from src.naver_scraper import run_naver_scraper
from src.coupang_search_scraper import scrape_coupang_search
from src.coupang_search_scraper import request_shutdown as search_shutdown
from src.coupang_product_scraper import scrape_product_details
from src.coupang_product_scraper import request_shutdown as product_shutdown

logger = setup_logging("main")

_shutting_down = False


def _handle_shutdown(signum, frame):
    """Signal handler for graceful shutdown."""
    global _shutting_down
    if _shutting_down:
        logger.warning("Force quit — exiting immediately.")
        raise SystemExit(1)
    _shutting_down = True
    sig_name = signal.Signals(signum).name
    logger.info(f"Received {sig_name} — shutting down gracefully after current product...")
    logger.info("(Press Ctrl+C again to force quit)")
    search_shutdown()
    product_shutdown()


async def main(mode: str = "full", keyword_limit: int | None = None):
    """Orchestrate the full pipeline.

    Modes:
        test:                Top 10 keywords end-to-end
        naver_only:          Just scrape Naver DataLab keywords
        coupang_first_pass:  Just scrape Coupang search results
        coupang_second_pass: Just scrape Coupang product pages
        full:                Run everything (300 keywords)
    """
    # Ensure output directories exist
    for d in [DATA_DIR, CHECKPOINT_DIR, LOG_DIR]:
        os.makedirs(d, exist_ok=True)

    init_database()

    if mode == "test":
        keyword_limit = keyword_limit or TEST_KEYWORD_COUNT
        logger.info(f"=== TEST MODE: {keyword_limit} keywords ===")
        await _run_full_pipeline(keyword_limit)

    elif mode == "naver_only":
        logger.info("=== NAVER ONLY MODE ===")
        keywords = await run_naver_scraper(TOP_N_KEYWORDS_NAVER)
        logger.info(f"Done. Scraped {len(keywords)} Naver keywords.")

    elif mode == "coupang_first_pass":
        logger.info("=== COUPANG FIRST PASS MODE ===")
        keywords = _load_keywords()
        if not keywords:
            logger.error("No Naver keywords found. Run naver_only first.")
            return
        limit = keyword_limit or TOP_N_KEYWORDS_COUPANG
        await scrape_coupang_search(keywords, keyword_limit=limit)

    elif mode == "coupang_second_pass":
        logger.info("=== COUPANG SECOND PASS MODE ===")
        results = await scrape_product_details()
        if not results:
            logger.error(
                "No product URLs to visit. Run coupang_first_pass first."
            )
            return
        save_combined_csv()
        logger.info("Combined CSV exported.")

    elif mode == "full":
        limit = keyword_limit or TOP_N_KEYWORDS_COUPANG
        logger.info(f"=== FULL MODE: {limit} keywords ===")
        await _run_full_pipeline(limit)

    else:
        logger.error(f"Unknown mode: {mode}")


async def _run_full_pipeline(keyword_limit: int):
    """Run the complete pipeline: Naver -> Coupang search -> Coupang products."""

    # Step 1: Naver keywords
    logger.info("--- Step 1: Scraping Naver DataLab keywords ---")
    keywords = _load_keywords()
    if not keywords:
        keywords = await run_naver_scraper(TOP_N_KEYWORDS_NAVER)
        if not keywords:
            logger.error("Failed to scrape Naver keywords. Aborting.")
            return
    else:
        logger.info(f"Using {len(keywords)} previously scraped Naver keywords.")

    # Take top N for Coupang
    coupang_keywords = keywords[:keyword_limit]
    logger.info(f"Using top {len(coupang_keywords)} keywords for Coupang scraping.")

    # Step 2: Coupang first pass
    logger.info("--- Step 2: Coupang first pass (search results) ---")
    search_results = await scrape_coupang_search(
        coupang_keywords, keyword_limit=keyword_limit
    )
    logger.info(f"First pass yielded {len(search_results)} products.")

    # Step 3: Coupang second pass
    logger.info("--- Step 3: Coupang second pass (product pages) ---")
    product_results = await scrape_product_details()
    logger.info(f"Second pass processed {len(product_results)} product URLs.")

    # Step 4: Export combined CSV
    save_combined_csv()
    logger.info("--- Pipeline complete! ---")
    logger.info(f"Results saved to {DATA_DIR}/")


def _load_keywords() -> list[dict]:
    """Try to load keywords from CSV (previously scraped)."""
    keywords = load_keywords_csv()
    if keywords:
        logger.info(f"Loaded {len(keywords)} keywords from CSV.")
    return keywords


def cli():
    parser = argparse.ArgumentParser(
        description="Coupang viability checker - scrape and analyze product competitiveness"
    )
    parser.add_argument(
        "--mode",
        default="full",
        choices=["naver_only", "coupang_first_pass", "coupang_second_pass",
                 "full", "test"],
        help="Pipeline mode to run (default: full)",
    )
    parser.add_argument(
        "--keyword-limit",
        type=int,
        default=None,
        help="Override number of keywords to process",
    )
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_shutdown)
    signal.signal(signal.SIGTERM, _handle_shutdown)

    asyncio.run(main(args.mode, args.keyword_limit))


if __name__ == "__main__":
    cli()
