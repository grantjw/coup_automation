"""Coupang second-pass scraper: individual product pages.

Uses undetected-chromedriver (Selenium) to visit each product URL and extract
the "한달간 XXX명 이상 구매했어요" purchase badge data.

This MUST run after the first pass is fully complete.

Supports parallel scraping with multiple browser workers (default: 2).
Workers share a global rate limiter and coordinated block recovery.
Self-healing: handles network errors, tries driver restart before sleep/wake cycle.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import undetected_chromedriver as uc
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By

from src.config import (
    COUPANG_PURCHASE_COUNT_PATTERN,
    BETWEEN_BATCH_DELAY,
    PRODUCT_BATCH_SIZE,
    NUM_PRODUCT_WORKERS,
    MIN_INTER_REQUEST_GAP,
    BLOCK_COOLDOWN,
    CHECKPOINT_FILE,
    CHECKPOINT_DIR,
    LOG_DIR,
)
from src.utils import setup_logging, now_iso
from src.storage import (
    update_product_badge,
    save_product_details_csv,
    get_unscraped_product_urls,
    save_combined_csv,
    init_database,
)

logger = setup_logging("coupang_product")

# Network error patterns that indicate WiFi was reset under us
_NETWORK_ERROR_PATTERNS = (
    "ERR_INTERNET_DISCONNECTED",
    "ERR_NAME_NOT_RESOLVED",
    "ERR_NETWORK_CHANGED",
    "ERR_CONNECTION_RESET",
    "ERR_CONNECTION_REFUSED",
    "net::ERR_",
    "disconnected",
)

# Thread-safe locks for shared resources
_save_lock = threading.Lock()
_checkpoint_lock = threading.Lock()
_driver_lock = threading.Lock()  # Prevents race condition in chromedriver patching

# --- Multi-worker coordination primitives ---
_pause_event = threading.Event()
_pause_event.set()  # Start in "running" state

_wifi_reset_lock = threading.Lock()

# Global rate limiter
_rate_lock = threading.Lock()
_last_request_time: float = 0.0

# Graceful shutdown
_shutdown_event = threading.Event()


def request_shutdown():
    """Called from main.py signal handler to stop all workers gracefully."""
    _shutdown_event.set()
    _pause_event.set()  # Unblock any workers waiting on pause


# ─────────────────────────────────────────────────────────
# Utility functions
# ─────────────────────────────────────────────────────────

def _random_sleep(min_s: float, max_s: float):
    import random
    time.sleep(random.uniform(min_s, max_s))


def _interruptible_sleep(seconds: float):
    """Sleep that can be interrupted by shutdown event."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if _shutdown_event.is_set():
            return
        time.sleep(min(1.0, deadline - time.time()))


def _is_network_error(exception: Exception) -> bool:
    """Check if an exception is a network-level error (WiFi yanked, etc.)."""
    msg = str(exception)
    return any(pattern in msg for pattern in _NETWORK_ERROR_PATTERNS)


def _kill_zombie_chromedrivers():
    """Kill any leftover chromedriver processes from previous crashed runs."""
    try:
        subprocess.run(
            ["pkill", "-f", "undetected_chromedriver"],
            capture_output=True, timeout=5,
        )
        time.sleep(2)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────
# Block recovery: sleep/wake (preferred) or WiFi reset (fallback)
# ─────────────────────────────────────────────────────────



def _can_sleep_wake() -> bool:
    """Check if sudo pmset works without password (NOPASSWD configured)."""
    try:
        result = subprocess.run(
            ["sudo", "-n", "pmset", "-g", "sched"],
            capture_output=True, timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _reset_wifi(wait_after: float = 10.0):
    """Toggle Wi-Fi off/on to get a fresh IP address from DHCP."""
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
        time.sleep(wait_after)
        # Verify connectivity
        deadline = time.time() + 30.0
        while time.time() < deadline:
            try:
                subprocess.run(
                    ["ping", "-c", "1", "-t", "2", "1.1.1.1"],
                    capture_output=True, timeout=5,
                )
                logger.info("Wi-Fi reset complete — connectivity verified.")
                return
            except Exception:
                time.sleep(2)
        logger.warning("Wi-Fi reset done but connectivity not verified.")
    except Exception as e:
        logger.warning(f"Wi-Fi reset failed: {e}")


def _coordinated_block_recovery(worker_label: str):
    """Coordinate block recovery across all workers.

    Strategy:
      1. If sudo pmset is available → exit with code 42 for sleep/wake (90s recovery)
      2. Otherwise → WiFi reset + 15 min cooldown (fallback)
    """
    _pause_event.clear()

    acquired = _wifi_reset_lock.acquire(blocking=False)
    if acquired:
        try:
            if _can_sleep_wake():
                # Preferred: sleep/wake via wrapper (90s total)
                logger.info(
                    f"[{worker_label}] IP-level block detected. "
                    f"Exiting for sleep/wake recovery (exit code 42)..."
                )
                for handler in logger.handlers:
                    handler.flush()
                os._exit(42)
            else:
                # Fallback: WiFi reset + cooldown
                logger.info(f"[{worker_label}] IP-level block — WiFi reset (sleep/wake not available)...")
                _reset_wifi(wait_after=15.0)
                logger.info(f"[{worker_label}] Cooling down for {BLOCK_COOLDOWN}s...")
                _interruptible_sleep(BLOCK_COOLDOWN)
                logger.info(f"[{worker_label}] Block recovery complete — resuming all workers.")
        finally:
            _pause_event.set()
            _wifi_reset_lock.release()
    else:
        if _can_sleep_wake():
            logger.info(f"[{worker_label}] Another worker triggered sleep/wake — exiting...")
            time.sleep(2)
            os._exit(42)
        else:
            logger.info(f"[{worker_label}] Another worker is handling WiFi reset — waiting...")
            _pause_event.wait()
            logger.info(f"[{worker_label}] Recovery finished by other worker — resuming.")


def _recover_from_block(worker_label: str, driver: uc.Chrome) -> uc.Chrome:
    """Smart block recovery: try fresh driver first, WiFi reset only if needed.

    Returns a new driver ready to use.
    """
    # Step 1: Quit old driver, create fresh one (new session, same IP)
    try:
        driver.quit()
    except Exception:
        pass

    logger.info(f"[{worker_label}] Trying fresh driver (session-level recovery)...")
    driver = _create_driver()

    try:
        driver.get("https://www.coupang.com")
        time.sleep(3)
        if "Access Denied" not in (driver.title or ""):
            logger.info(f"[{worker_label}] Session-level recovery succeeded! Resuming.")
            return driver
    except WebDriverException as e:
        if _is_network_error(e):
            logger.info(f"[{worker_label}] Network error during recovery — waiting for WiFi...")
            _check_pause(worker_label)
            try:
                driver.quit()
            except Exception:
                pass
            driver = _create_driver()
            return driver
    except Exception:
        pass

    # Step 2: Fresh driver also blocked → IP-level block, need sleep/wake
    logger.warning(f"[{worker_label}] Fresh driver also blocked — IP-level block. Sleep/wake needed.")
    try:
        driver.quit()
    except Exception:
        pass

    _coordinated_block_recovery(worker_label)

    driver = _create_driver()
    return driver


# ─────────────────────────────────────────────────────────
# Rate limiting
# ─────────────────────────────────────────────────────────

def _wait_for_rate_limit():
    """Global rate limiter with interruptible sleep."""
    global _last_request_time
    with _rate_lock:
        now = time.time()
        gap = MIN_INTER_REQUEST_GAP - (now - _last_request_time)
        if gap > 0:
            sleep_time = gap
        else:
            _last_request_time = now
            return

    # Sleep in small increments so shutdown can interrupt
    deadline = time.time() + sleep_time
    while time.time() < deadline:
        if _shutdown_event.is_set():
            return
        time.sleep(min(0.5, deadline - time.time()))

    with _rate_lock:
        _last_request_time = time.time()


def _check_pause(worker_label: str):
    """Block until pause event is set (another worker finished recovery)."""
    if not _pause_event.is_set():
        logger.info(f"[{worker_label}] Paused — waiting for block recovery to finish...")
        _pause_event.wait()
        logger.info(f"[{worker_label}] Resumed after block recovery.")


# ─────────────────────────────────────────────────────────
# Driver creation
# ─────────────────────────────────────────────────────────

def _create_driver() -> uc.Chrome:
    """Create an undetected Chrome driver with timeouts."""
    with _driver_lock:
        options = uc.ChromeOptions()
        options.add_argument("--incognito")
        options.add_argument("--lang=ko-KR")
        options.add_argument("--window-size=1920,1080")
        driver = uc.Chrome(options=options, headless=False)
    driver.set_page_load_timeout(30)
    return driver


# ─────────────────────────────────────────────────────────
# Main entry point
# ─────────────────────────────────────────────────────────

async def scrape_product_details(product_urls: list[dict] | None = None) -> list[dict]:
    """Visit each product URL and extract purchase badge data."""
    init_database()

    # Clean up zombie chromedrivers from previous crashed runs
    _kill_zombie_chromedrivers()

    if product_urls is None:
        product_urls = get_unscraped_product_urls()

    if not product_urls:
        logger.info("No product URLs to process.")
        return []

    # Resume: skip already-visited URLs
    visited = _load_visited_urls()
    remaining = [p for p in product_urls if p["product_url"] not in visited]

    if visited:
        logger.info(
            f"Resuming: {len(visited)} URLs already visited, "
            f"{len(remaining)} remaining"
        )

    if not remaining:
        logger.info("All product URLs already visited. Nothing to do.")
        return []

    num_workers = min(NUM_PRODUCT_WORKERS, len(remaining))
    logger.info(
        f"Starting second-pass scraping for {len(remaining)} product URLs "
        f"with {num_workers} parallel browser(s)"
    )

    # Round-robin split across workers
    chunks = [[] for _ in range(num_workers)]
    for i, url_data in enumerate(remaining):
        chunks[i % num_workers].append(url_data)

    all_results = []

    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        futures = {
            executor.submit(_worker_scrape_products, wid, chunk): wid
            for wid, chunk in enumerate(chunks)
        }
        for future in as_completed(futures):
            wid = futures[future]
            try:
                results = future.result()
                all_results.extend(results)
                logger.info(f"Worker {wid + 1} finished with {len(results)} products")
            except Exception as e:
                logger.error(f"Worker {wid + 1} failed: {e}")

    save_combined_csv()

    with_badge = sum(1 for r in all_results if r["has_purchase_badge"] == 1)
    errors = sum(1 for r in all_results if r["has_purchase_badge"] == -1)

    if _shutdown_event.is_set():
        total_visited = len(_load_visited_urls())
        logger.info(
            f"Graceful shutdown. Processed {len(all_results)} products this session. "
            f"Total progress: {total_visited}/{len(product_urls)} URLs. "
            f"Resume with: python -m src.main --mode coupang_second_pass"
        )
    else:
        logger.info(f"Second pass complete. Processed {len(all_results)} product URLs")

    logger.info(
        f"  With purchase badge: {with_badge}, "
        f"Without: {len(all_results) - with_badge - errors}, "
        f"Errors: {errors}"
    )
    return all_results


# ─────────────────────────────────────────────────────────
# Worker loop
# ─────────────────────────────────────────────────────────

def _worker_scrape_products(
    worker_id: int,
    product_urls: list[dict],
) -> list[dict]:
    """Worker: scrapes product URLs in batches with self-healing recovery."""
    worker_label = f"W{worker_id + 1}"
    all_results = []

    batches = [
        product_urls[i : i + PRODUCT_BATCH_SIZE]
        for i in range(0, len(product_urls), PRODUCT_BATCH_SIZE)
    ]

    for batch_idx, batch in enumerate(batches):
        if _shutdown_event.is_set():
            logger.info(f"[{worker_label}] Shutdown — stopping after {len(all_results)} products.")
            return all_results

        _check_pause(worker_label)

        logger.info(
            f"[{worker_label}] Batch {batch_idx + 1}/{len(batches)} "
            f"({len(batch)} URLs)"
        )

        driver = _create_driver()

        try:
            # Visit homepage with self-healing
            driver = _ensure_homepage(driver, worker_label)
            if driver is None:
                logger.error(f"[{worker_label}] Cannot reach homepage. Skipping batch.")
                continue

            for url_idx, url_data in enumerate(batch):
                if _shutdown_event.is_set():
                    logger.info(f"[{worker_label}] Shutdown — finishing batch early.")
                    break

                _check_pause(worker_label)
                _wait_for_rate_limit()

                product_url = url_data["product_url"]
                logger.info(
                    f"[{worker_label}]   [{url_idx + 1}/{len(batch)}] "
                    f"{product_url[:80]}..."
                )

                result = _scrape_single_product(driver, product_url)

                # Handle block or network error
                if result["has_purchase_badge"] in (-2, -3):
                    reason = "blocked" if result["has_purchase_badge"] == -2 else "network error"
                    logger.warning(f"[{worker_label}]   {reason.title()} — recovering...")

                    driver = _recover_from_block(worker_label, driver)

                    # Retry on fresh driver
                    _wait_for_rate_limit()
                    result = _scrape_single_product(driver, product_url)

                    if result["has_purchase_badge"] in (-2, -3):
                        logger.warning(
                            f"[{worker_label}]   Still {reason} after recovery — "
                            f"second attempt..."
                        )
                        driver = _recover_from_block(worker_label, driver)
                        _wait_for_rate_limit()
                        result = _scrape_single_product(driver, product_url)
                        if result["has_purchase_badge"] in (-2, -3):
                            result["has_purchase_badge"] = -1

                all_results.append(result)

                with _save_lock:
                    update_product_badge(
                        product_url,
                        result["has_purchase_badge"],
                        result["purchase_count"],
                    )
                    save_product_details_csv([result])

                _mark_url_visited(product_url)

                # No per-product sleep — rate limiter handles timing

        except Exception as e:
            logger.error(f"[{worker_label}] Unexpected error in batch: {e}")
        finally:
            try:
                driver.quit()
            except Exception:
                pass

        # Delay between batches (session break)
        if batch_idx < len(batches) - 1:
            logger.info(
                f"[{worker_label}]   Batch {batch_idx + 1} complete. "
                f"Pausing 30-60s between batches..."
            )
            _random_sleep(*BETWEEN_BATCH_DELAY)

    return all_results


def _ensure_homepage(driver: uc.Chrome, worker_label: str) -> uc.Chrome | None:
    """Visit Coupang homepage, recovering from blocks and network errors.

    Returns a working driver or None if unrecoverable.
    """
    max_attempts = 5
    for attempt in range(max_attempts):
        if _shutdown_event.is_set():
            return driver

        try:
            driver.get("https://www.coupang.com")
            time.sleep(3)

            if "Access Denied" not in (driver.title or ""):
                return driver

            # Homepage blocked
            logger.warning(
                f"[{worker_label}] Homepage blocked (attempt {attempt + 1}/{max_attempts})."
            )
            driver = _recover_from_block(worker_label, driver)

        except WebDriverException as e:
            if _is_network_error(e):
                logger.warning(f"[{worker_label}] Network error on homepage — waiting for recovery...")
                # Wait if another worker is doing WiFi reset
                _check_pause(worker_label)
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = _create_driver()
            else:
                logger.error(f"[{worker_label}] Homepage error: {e}")
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = _create_driver()

    logger.error(f"[{worker_label}] Failed to reach homepage after {max_attempts} attempts.")
    try:
        driver.quit()
    except Exception:
        pass
    return None


# ─────────────────────────────────────────────────────────
# Single product scraping
# ─────────────────────────────────────────────────────────

def _scrape_single_product(driver: uc.Chrome, product_url: str) -> dict:
    """Visit a single product page and extract purchase badge data.

    Return codes for has_purchase_badge:
      1  = badge found
      0  = no badge
     -1  = error
     -2  = blocked by Coupang
     -3  = network error (WiFi was reset under us)
    """
    scraped_at = now_iso()

    try:
        driver.get(product_url)
        time.sleep(3)

        title = driver.title or ""
        if "access denied" in title.lower():
            return {
                "product_url": product_url,
                "has_purchase_badge": -2,
                "purchase_count": 0,
                "scraped_at": scraped_at,
            }

        # Human-like scrolling
        import random
        for _ in range(random.randint(1, 3)):
            driver.execute_script(f"window.scrollBy(0, {random.randint(300, 800)})")
            time.sleep(random.uniform(0.5, 1.5))

        has_badge, count = _extract_purchase_badge(driver)

        return {
            "product_url": product_url,
            "has_purchase_badge": has_badge,
            "purchase_count": count,
            "scraped_at": scraped_at,
        }

    except WebDriverException as e:
        if _is_network_error(e):
            logger.warning(f"    Network error visiting {product_url[:60]}: {e}")
            return {
                "product_url": product_url,
                "has_purchase_badge": -3,  # Network error marker
                "purchase_count": 0,
                "scraped_at": scraped_at,
            }
        logger.warning(f"    WebDriver error visiting {product_url[:60]}: {e}")
        return {
            "product_url": product_url,
            "has_purchase_badge": -1,
            "purchase_count": 0,
            "scraped_at": scraped_at,
        }
    except Exception as e:
        logger.warning(f"    Error visiting {product_url[:60]}: {e}")
        return {
            "product_url": product_url,
            "has_purchase_badge": -1,
            "purchase_count": 0,
            "scraped_at": scraped_at,
        }


def _extract_purchase_badge(driver: uc.Chrome) -> tuple[int, int]:
    """Look for purchase badge on the product page."""
    try:
        body_text = driver.find_element(By.TAG_NAME, "body").text
        match = re.search(COUPANG_PURCHASE_COUNT_PATTERN, body_text)
        if match:
            count = int(match.group(1).replace(",", ""))
            logger.debug(f"    Found purchase badge (visible text): {count}명")
            return 1, count

        html = driver.page_source
        rendered_pattern = r"한\s*달간\s*<[^>]*>(\d[\d,]*)<[^>]*>\s*구매했어요"
        match = re.search(rendered_pattern, html)
        if match:
            count = int(match.group(1).replace(",", ""))
            logger.debug(f"    Found purchase badge (HTML): {count}명")
            return 1, count

        logger.debug("    No purchase badge found")
        return 0, 0

    except Exception as e:
        logger.debug(f"    Error extracting badge: {e}")
        return 0, 0


# ─────────────────────────────────────────────────────────
# Checkpoint persistence
# ─────────────────────────────────────────────────────────

def _load_visited_urls() -> set[str]:
    with _checkpoint_lock:
        if not os.path.exists(CHECKPOINT_FILE):
            return set()
        try:
            with open(CHECKPOINT_FILE, "r") as f:
                checkpoint = json.load(f)
            return set(checkpoint.get("coupang_second_pass", {}).get("visited_urls", []))
        except Exception:
            return set()


def _mark_url_visited(url: str):
    with _checkpoint_lock:
        os.makedirs(CHECKPOINT_DIR, exist_ok=True)

        checkpoint = {}
        if os.path.exists(CHECKPOINT_FILE):
            try:
                with open(CHECKPOINT_FILE, "r") as f:
                    checkpoint = json.load(f)
            except Exception:
                pass

        if "coupang_second_pass" not in checkpoint:
            checkpoint["coupang_second_pass"] = {"visited_urls": []}

        checkpoint["coupang_second_pass"]["visited_urls"].append(url)

        with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
            json.dump(checkpoint, f, ensure_ascii=False, indent=2)
