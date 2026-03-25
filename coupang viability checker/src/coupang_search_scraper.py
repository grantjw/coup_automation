"""Coupang first-pass scraper: search results page.

Uses undetected-chromedriver (Selenium) to bypass Coupang's Akamai bot detection.
Playwright gets blocked by Coupang's CDN, but undetected-chromedriver works.

For each keyword, searches on Coupang and extracts product data from the first
page of results WITHOUT clicking into any product pages.

Supports parallel scraping with multiple browser workers (default: 3).
"""

import json
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from src.config import (
    COUPANG_SEARCH_URL,
    COUPANG_BASE_URL,
    COUPANG_PRODUCT_ITEM,
    COUPANG_PRODUCT_NAME,
    COUPANG_PRODUCT_RATING_AREA,
    COUPANG_PRODUCT_RATING_STARS,
    COUPANG_AD_BADGE,
    COUPANG_PRODUCT_LIST_CONTAINER,
    BETWEEN_KEYWORD_DELAY,
    RETRY_DELAYS,
    MAX_RETRIES,
    NUM_SEARCH_WORKERS,
    KEYWORDS_BEFORE_BREAK,
    KEYWORD_BREAK_DURATION,
    BLOCK_COOLDOWN,
    CHECKPOINT_FILE,
    CHECKPOINT_DIR,
    LOG_DIR,
)
from src.utils import setup_logging, now_iso
from src.storage import (
    save_search_results_csv,
    insert_search_results,
    get_scraped_keywords,
    init_database,
)

logger = setup_logging("coupang_search")

# Thread-safe locks for shared resources
_save_lock = threading.Lock()
_checkpoint_lock = threading.Lock()
_driver_lock = threading.Lock()  # Prevents race condition in chromedriver patching

# Graceful shutdown — set by signal handler, checked by workers before each keyword
_shutdown_event = threading.Event()


def request_shutdown():
    """Called from main.py signal handler to stop all workers gracefully."""
    _shutdown_event.set()


def _random_sleep(min_s: float, max_s: float):
    """Synchronous random sleep."""
    import random
    time.sleep(random.uniform(min_s, max_s))


def _reset_wifi(wait_after: float = 10.0):
    """Toggle Wi-Fi off/on to get a fresh IP address from DHCP.

    This is the programmatic equivalent of restarting the laptop —
    Coupang's Akamai CDN blocks by IP, and a DHCP renewal usually
    assigns a new one.
    """
    import subprocess

    logger.info("Resetting Wi-Fi to obtain a new IP address...")
    try:
        subprocess.run(
            ["networksetup", "-setairportpower", "en0", "off"],
            check=True, capture_output=True,
        )
        time.sleep(3)
        subprocess.run(
            ["networksetup", "-setairportpower", "en0", "on"],
            check=True, capture_output=True,
        )
        # Wait for Wi-Fi to reconnect and get a new DHCP lease
        time.sleep(wait_after)
        logger.info("Wi-Fi reset complete — new IP should be assigned.")
    except Exception as e:
        logger.warning(f"Wi-Fi reset failed: {e}. Falling back to cooldown.")


def _create_driver() -> uc.Chrome:
    """Create an undetected Chrome driver instance in incognito mode.

    Uses a lock to prevent race conditions when multiple workers
    try to patch chromedriver simultaneously.
    """
    with _driver_lock:
        options = uc.ChromeOptions()
        options.add_argument("--incognito")
        options.add_argument("--lang=ko-KR")
        options.add_argument("--window-size=1920,1080")
        driver = uc.Chrome(options=options, headless=False)
    return driver


def _clear_browser_data(driver: uc.Chrome):
    """Clear all browsing data: cookies, localStorage, sessionStorage.

    This ensures each keyword search starts from a completely clean state,
    equivalent to opening a fresh incognito window.
    """
    driver.delete_all_cookies()
    try:
        driver.execute_script("window.localStorage.clear();")
        driver.execute_script("window.sessionStorage.clear();")
    except Exception:
        pass  # May fail if no page is loaded yet


async def scrape_coupang_search(
    keywords: list[dict],
    keyword_limit: int | None = None,
) -> list[dict]:
    """Scrape Coupang search results for a list of keywords using parallel workers.

    Uses incognito mode + full data clearing between each keyword search
    to ensure unbiased, unpersonalized search results.

    Although this is an async function (for compatibility with the pipeline),
    it runs synchronous Selenium code internally via ThreadPoolExecutor.
    """
    init_database()

    if keyword_limit:
        keywords = keywords[:keyword_limit]

    # Resume: skip already-scraped keywords
    already_scraped = get_scraped_keywords()
    remaining = [kw for kw in keywords if kw["keyword"] not in already_scraped]

    if already_scraped:
        logger.info(
            f"Resuming: {len(already_scraped)} keywords already scraped, "
            f"{len(remaining)} remaining"
        )

    if not remaining:
        logger.info("All keywords already scraped. Nothing to do.")
        return []

    # Determine number of workers (don't use more workers than keywords)
    num_workers = min(NUM_SEARCH_WORKERS, len(remaining))
    logger.info(
        f"Starting Coupang first-pass scraping for {len(remaining)} keywords "
        f"with {num_workers} parallel browser(s)"
    )

    # Split keywords evenly across workers using round-robin
    chunks = [[] for _ in range(num_workers)]
    for i, kw in enumerate(remaining):
        chunks[i % num_workers].append(kw)

    all_results = []

    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = {
            executor.submit(
                _worker_scrape_keywords,
                worker_id,
                chunk,
                len(remaining),
            ): worker_id
            for worker_id, chunk in enumerate(chunks)
        }

        for future in as_completed(futures):
            worker_id = futures[future]
            try:
                results = future.result()
                all_results.extend(results)
                logger.info(
                    f"Worker {worker_id + 1} finished with {len(results)} products"
                )
            except Exception as e:
                logger.error(f"Worker {worker_id + 1} failed: {e}")

    if _shutdown_event.is_set():
        total_done = len(get_scraped_keywords())
        logger.info(
            f"Graceful shutdown. Scraped {len(all_results)} products this session. "
            f"Total keywords done: {total_done}/{len(keywords)}. "
            f"Resume with: python -m src.main --mode coupang_first_pass"
        )
    else:
        logger.info(
            f"First pass complete. Total products scraped: {len(all_results)}"
        )
    return all_results


def _worker_scrape_keywords(
    worker_id: int,
    keywords: list[dict],
    total_keywords: int,
) -> list[dict]:
    """Worker function: scrapes a subset of keywords with its own browser."""
    worker_label = f"W{worker_id + 1}"
    results = []

    driver = _create_driver()

    try:
        # Visit homepage with retry — IP may be temporarily flagged
        logger.info(f"[{worker_label}] Visiting Coupang homepage...")
        homepage_ok = False
        for hp_attempt in range(5):
            driver.get("https://www.coupang.com")
            time.sleep(3)
            if "Access Denied" not in (driver.title or ""):
                homepage_ok = True
                break
            logger.warning(
                f"[{worker_label}] Homepage blocked (attempt {hp_attempt + 1}/5). "
                f"Resetting Wi-Fi for new IP..."
            )
            driver.quit()
            _reset_wifi(wait_after=15.0)
            driver = _create_driver()

        if not homepage_ok:
            logger.error(f"[{worker_label}] Coupang homepage blocked after 5 attempts.")
            return results

        logger.info(
            f"[{worker_label}] Homepage loaded. Processing {len(keywords)} keywords."
        )

        for idx, kw_data in enumerate(keywords):
            if _shutdown_event.is_set():
                logger.info(
                    f"[{worker_label}] Shutdown requested — stopping after "
                    f"{idx}/{len(keywords)} keywords."
                )
                break

            keyword = kw_data["keyword"]
            keyword_rank = kw_data["rank"]

            logger.info(
                f"[{worker_label}] [{idx + 1}/{len(keywords)}] "
                f"Searching: '{keyword}' (Naver rank #{keyword_rank})"
            )

            # Clear ALL browsing data between searches
            _clear_browser_data(driver)

            products = _scrape_single_keyword(
                driver, keyword, keyword_rank, worker_label
            )

            if products:
                _flag_duplicate_listings(products)
                results.extend(products)
                # Thread-safe save
                with _save_lock:
                    save_search_results_csv(products)
                    insert_search_results(products)
                logger.info(
                    f"[{worker_label}]   Found {len(products)} products for '{keyword}'"
                )
                was_blocked = False
            else:
                logger.warning(
                    f"[{worker_label}]   No products found for '{keyword}'"
                )
                was_blocked = True

            with _checkpoint_lock:
                _save_checkpoint(keyword, idx + 1, len(keywords))

            # Delay between keywords — longer if we just got blocked
            if idx < len(keywords) - 1:
                if was_blocked:
                    # Quit browser, reset Wi-Fi for new IP, then resume
                    logger.info(
                        f"[{worker_label}]   Block detected — resetting Wi-Fi "
                        f"for new IP..."
                    )
                    driver.quit()
                    _reset_wifi(wait_after=15.0)
                    driver = _create_driver()
                    driver.get("https://www.coupang.com")
                    time.sleep(5)
                elif (idx + 1) % KEYWORDS_BEFORE_BREAK == 0:
                    # Periodic break to stay under the radar
                    logger.info(
                        f"[{worker_label}]   Periodic break after "
                        f"{KEYWORDS_BEFORE_BREAK} keywords..."
                    )
                    _random_sleep(*KEYWORD_BREAK_DURATION)
                    _clear_browser_data(driver)
                    driver.get("https://www.coupang.com")
                    time.sleep(5)
                else:
                    _random_sleep(*BETWEEN_KEYWORD_DELAY)

    finally:
        try:
            driver.quit()
        except Exception:
            pass

    return results


def _scrape_single_keyword(
    driver: uc.Chrome, keyword: str, keyword_rank: int,
    worker_label: str = "",
) -> list[dict]:
    """Scrape search results for a single keyword.

    If blocked, returns empty immediately (no retries — retries extend
    the block duration). The caller handles cooldown and retry scheduling.
    """
    try:
        encoded_kw = urllib.parse.quote(keyword)
        url = COUPANG_SEARCH_URL.format(keyword=encoded_kw)
        driver.get(url)
        time.sleep(3)

        # Check if blocked — return immediately, don't retry
        if _is_blocked(driver):
            logger.warning(
                f"[{worker_label}]   Blocked for '{keyword}' — skipping (no retries)"
            )
            _log_failure(keyword, "Blocked by Coupang")
            return []

        # Wait for products to load
        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, COUPANG_PRODUCT_ITEM)
                )
            )
        except TimeoutException:
            logger.warning(
                f"[{worker_label}]   No products found for '{keyword}'"
            )
            return []

        # Extract products
        products = _extract_products(driver, keyword, keyword_rank)
        return products

    except Exception as e:
        logger.error(
            f"[{worker_label}]   Error scraping '{keyword}': {e}"
        )
        _log_failure(keyword, str(e))
        return []


def _extract_products(
    driver: uc.Chrome, keyword: str, keyword_rank: int
) -> list[dict]:
    """Parse search results page and extract product data using Selenium.

    Only extracts products from the main ProductList container, excluding
    recommendation sections like "이 상품을 검색한 다른 분들이 함께 본 상품"
    and "오늘 판매자 특가".
    """
    scraped_at = now_iso()
    products = []

    # Scope to the main ProductList container only
    containers = driver.find_elements(
        By.CSS_SELECTOR, COUPANG_PRODUCT_LIST_CONTAINER
    )
    if not containers:
        logger.warning(f"  No ProductList container found for '{keyword}'")
        return products

    # Use the first ProductList container (main search results)
    main_container = containers[0]
    items = main_container.find_elements(By.CSS_SELECTOR, COUPANG_PRODUCT_ITEM)

    if not items:
        logger.warning(f"  No product items found for '{keyword}'")
        return products

    logger.debug(f"  Found {len(items)} product items on page")

    for i, item in enumerate(items):
        try:
            # Check if this is an ad
            is_ad = 0
            ad_badges = item.find_elements(By.CSS_SELECTOR, COUPANG_AD_BADGE)
            if ad_badges:
                is_ad = 1

            # Extract product URL from the first <a> tag
            links = item.find_elements(By.TAG_NAME, "a")
            product_url = ""
            if links:
                href = links[0].get_attribute("href") or ""
                if href and not href.startswith("http"):
                    product_url = COUPANG_BASE_URL + href
                else:
                    product_url = href

            # Extract product title
            name_els = item.find_elements(By.CSS_SELECTOR, COUPANG_PRODUCT_NAME)
            product_title = name_els[0].text.strip() if name_els else ""

            if not product_title:
                continue

            # Extract review score from aria-label
            review_score = 0.0
            rating_areas = item.find_elements(
                By.CSS_SELECTOR, COUPANG_PRODUCT_RATING_AREA
            )
            if rating_areas:
                star_els = rating_areas[0].find_elements(
                    By.CSS_SELECTOR, COUPANG_PRODUCT_RATING_STARS
                )
                if star_els:
                    aria_label = star_els[0].get_attribute("aria-label") or ""
                    try:
                        review_score = float(aria_label)
                    except ValueError:
                        review_score = 0.0

            # Extract review count from text like "(19)" in the rating area
            review_count = 0
            if rating_areas:
                rating_text = rating_areas[0].text
                # Pattern: "(number)" - the number may contain commas
                count_match = re.search(r"\(([\d,]+)\)", rating_text)
                if count_match:
                    try:
                        review_count = int(
                            count_match.group(1).replace(",", "")
                        )
                    except ValueError:
                        review_count = 0

            products.append({
                "keyword": keyword,
                "keyword_rank": keyword_rank,
                "product_position": i + 1,
                "product_title": product_title,
                "review_count": review_count,
                "review_score": review_score,
                "product_url": product_url,
                "is_ad": is_ad,
                "scraped_at": scraped_at,
            })

        except Exception as e:
            logger.debug(f"  Failed to extract product at index {i}: {e}")
            continue

    return products


def _flag_duplicate_listings(products: list[dict]) -> None:
    """Flag products whose title prefix (before first comma) is shared.

    All products in the list belong to the same keyword. If 2+ products
    share the same title prefix, every one of them gets duplicate_listings=1.
    """
    from collections import Counter

    prefixes = []
    for p in products:
        title = p.get("product_title", "")
        prefix = title.split(",", 1)[0].strip()
        prefixes.append(prefix)

    prefix_counts = Counter(prefixes)

    for p, prefix in zip(products, prefixes):
        p["duplicate_listings"] = 1 if prefix_counts[prefix] >= 2 else 0


def _is_blocked(driver: uc.Chrome) -> bool:
    """Check if Coupang is serving a block page."""
    try:
        title = driver.title or ""
        if "access denied" in title.lower():
            return True

        body = driver.find_element(By.TAG_NAME, "body").text[:500]
        block_indicators = ["access denied", "blocked", "captcha", "robot"]
        for indicator in block_indicators:
            if indicator in body.lower():
                return True
        return False
    except Exception:
        return False


def _save_checkpoint(keyword: str, current_idx: int, total: int):
    """Save progress to checkpoint file."""
    os.makedirs(CHECKPOINT_DIR, exist_ok=True)

    checkpoint = {}
    if os.path.exists(CHECKPOINT_FILE):
        try:
            with open(CHECKPOINT_FILE, "r") as f:
                checkpoint = json.load(f)
        except Exception:
            pass

    if "coupang_first_pass" not in checkpoint:
        checkpoint["coupang_first_pass"] = {"completed_keywords": []}

    checkpoint["coupang_first_pass"]["completed_keywords"].append(keyword)
    checkpoint["coupang_first_pass"]["current_index"] = current_idx
    checkpoint["coupang_first_pass"]["total"] = total

    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump(checkpoint, f, ensure_ascii=False, indent=2)


def _log_failure(keyword: str, error: str):
    """Log a failed keyword to the failures file."""
    os.makedirs(LOG_DIR, exist_ok=True)
    failures_file = os.path.join(LOG_DIR, "failed_keywords.json")

    with _save_lock:
        failures = []
        if os.path.exists(failures_file):
            try:
                with open(failures_file, "r") as f:
                    failures = json.load(f)
            except Exception:
                pass

        failures.append({
            "keyword": keyword,
            "error": error,
            "timestamp": now_iso(),
        })

        with open(failures_file, "w", encoding="utf-8") as f:
            json.dump(failures, f, ensure_ascii=False, indent=2)


def _dump_page_html(driver: uc.Chrome, prefix: str):
    """Save current page HTML to logs for debugging."""
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, f"{prefix}_{now_iso().replace(':', '-')}.html")
    try:
        html = driver.page_source
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"  Page HTML dumped to {path}")
    except Exception as e:
        logger.error(f"  Failed to dump page HTML: {e}")
