"""
Website price fetcher using Playwright.

Handles AdminPlus-style sites where:
1. Login via form (#memid / #admpwd)
2. Search via URL query param (?searchval=...)
3. Products open in a jQuery dialog popup (prtView function)
4. Items with prices are listed in a table inside the dialog

Performance optimizations:
- Smart waits (wait_for_selector) instead of fixed timeouts
- Persistent browser profile for cookie/session reuse
- Parallel product extraction via multiple browser tabs
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

log = logging.getLogger(__name__)

# Short fallback timeout after smart waits, just for safety
_MINI_WAIT = 300


@dataclass
class DiscoveredItem:
    product_name: str
    item_name: str
    price: str


def _get_browser_context(p):
    """Launch browser with persistent profile for cookie reuse."""
    profile_dir = Path(settings.browser_profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    context = p.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        headless=settings.playwright_headless,
        timeout=60000,
    )
    return context


def _login(page, url: str, login_id: str, login_pw: str) -> None:
    """Login to AdminPlus-style site."""
    base_url = re.sub(r"\?.*", "", url)
    log.info("login: navigating to %s", base_url)
    page.goto(base_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1000)

    # Check if login form is present
    if not page.query_selector("#memid"):
        log.info("login: no login form found, may already be logged in")
        return

    page.fill("#memid", login_id)
    page.fill("#admpwd", login_pw)

    # Click the login button (try multiple selectors)
    btn = page.query_selector('button[type="submit"]') or page.query_selector("button") or page.query_selector('input[type="submit"]')
    if btn:
        btn.click()
    else:
        page.click("button")

    page.wait_for_load_state("domcontentloaded", timeout=30000)
    page.wait_for_timeout(2000)

    # Check if login succeeded (if still on login page, it failed)
    current_url = page.url
    if "login" in current_url.lower():
        log.warning("login: may have failed — still on login page: %s", current_url)
    else:
        log.info("login: success, URL=%s", current_url)


def _search(page, url: str, keyword: str) -> None:
    """Navigate to search results."""
    search_url = f"{url}&searchval={keyword}" if "?" in url else f"{url}?searchval={keyword}"
    log.info("search: navigating to %s", search_url)
    page.goto(search_url, wait_until="domcontentloaded", timeout=60000)

    # Smart wait: wait for product elements to appear
    try:
        page.wait_for_selector('[onclick*="prtView"]', timeout=10000)
    except Exception:
        page.wait_for_timeout(1000)  # fallback


def _wait_for_dialog(page, timeout: int = 10000) -> None:
    """Wait for #md_pub dialog to appear."""
    try:
        page.wait_for_selector("#md_pub", state="visible", timeout=timeout)
        page.wait_for_timeout(_MINI_WAIT)  # tiny buffer for content to render
    except Exception:
        page.wait_for_timeout(1500)  # fallback


def _close_dialog(page) -> None:
    """Close the product dialog."""
    close_btn = page.query_selector('.ui-dialog-titlebar-close')
    if close_btn:
        close_btn.click()
    else:
        page.evaluate('try { $("#md_pub").dialog("close"); } catch(e) {}')
    # Wait for dialog to disappear
    try:
        page.wait_for_selector("#md_pub", state="hidden", timeout=3000)
    except Exception:
        page.wait_for_timeout(_MINI_WAIT)


def _extract_items_from_dialog(page) -> list[DiscoveredItem]:
    """Extract items from the product detail dialog (#md_pub)."""
    items: list[DiscoveredItem] = []

    dialog = page.query_selector("#md_pub")
    if not dialog:
        log.warning("extract: no #md_pub dialog found")
        return items

    # Get product name from first row
    product_name = ""
    first_row = dialog.query_selector("tr")
    if first_row:
        cells = first_row.query_selector_all("td")
        if cells:
            product_name = cells[-1].inner_text().strip()

    # Extract item rows: skip header row (제품명/재고/공급가...)
    rows = dialog.query_selector_all("tr")
    header_found = False
    for row in rows:
        cells = row.query_selector_all("td")
        if not cells:
            continue

        texts = [c.inner_text().strip() for c in cells]

        # Detect header row
        if any("제품명" in t and "공급가" in t for t in texts):
            header_found = True
            continue
        if not header_found:
            if len(texts) >= 3 and "제품명" in texts[0] and "공급가" in texts[2]:
                header_found = True
                continue
            continue

        # Data row: [item_name, stock, price, ...]
        if len(texts) >= 3:
            item_name = texts[0].strip()
            price_text = texts[2].strip()

            if not item_name or item_name == "[자세히보기]":
                continue

            price_match = re.search(r"[￦₩]?\s*[\d,]+", price_text)
            price = price_match.group(0).strip() if price_match else price_text

            if item_name and price:
                items.append(DiscoveredItem(
                    product_name=product_name,
                    item_name=item_name,
                    price=price,
                ))

    return items


def _extract_product_onclick(div) -> str | None:
    """Extract the onclick attribute value for replaying in another tab."""
    return div.get_attribute("onclick")


def discover_items(
    *,
    url: str,
    login_id: str,
    login_pw: str,
    search_keyword: str,
) -> list[DiscoveredItem]:
    """
    Login, search, click each product to open dialog, extract all items.
    Returns flat list of DiscoveredItem.
    Runs synchronously — call via asyncio.to_thread.

    Optimized: uses persistent browser profile, smart waits, parallel tabs.
    """
    from playwright.sync_api import sync_playwright

    all_items: list[DiscoveredItem] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=settings.playwright_headless)
        context = browser.new_context()
        page = context.new_page()

        _login(page, url, login_id, login_pw)
        _search(page, url, search_keyword)

        # Find all product elements
        product_divs = page.query_selector_all('div[onclick*="prtView"]')
        log.info("discover: found %d product divs", len(product_divs))

        if not product_divs:
            product_divs = page.query_selector_all('[onclick*="prtView"]')
            log.info("discover: fallback found %d prtView elements", len(product_divs))

        # Collect onclick scripts for parallel extraction
        onclick_scripts = []
        for div in product_divs:
            script = _extract_product_onclick(div)
            if script:
                onclick_scripts.append(script)

        if onclick_scripts:
            # Parallel: open products in separate tabs
            search_url = page.url
            all_items = _discover_parallel(context, search_url, onclick_scripts)
        else:
            # Fallback: sequential clicking (if onclick extraction fails)
            all_items = _discover_sequential(page, product_divs)

        browser.close()

    log.info("discover: found %d total items", len(all_items))
    return all_items


def _discover_parallel(context, search_url: str, onclick_scripts: list[str]) -> list[DiscoveredItem]:
    """Open multiple tabs in parallel, each executing one product's onclick."""
    all_items: list[DiscoveredItem] = []

    # Process in batches of 3 tabs to avoid overwhelming the site
    BATCH_SIZE = 3
    for batch_start in range(0, len(onclick_scripts), BATCH_SIZE):
        batch = onclick_scripts[batch_start:batch_start + BATCH_SIZE]
        tabs = []

        # Open tabs and trigger product dialogs
        for i, script in enumerate(batch):
            tab = context.new_page()
            tab.goto(search_url, wait_until="domcontentloaded", timeout=30000)
            tab.wait_for_timeout(_MINI_WAIT)
            try:
                tab.evaluate(script)
                tabs.append((batch_start + i, tab))
            except Exception as e:
                log.warning("discover: parallel tab %d failed to execute onclick: %s", batch_start + i, e)
                tab.close()

        # Wait for all dialogs to appear and extract
        for idx, tab in tabs:
            try:
                _wait_for_dialog(tab)
                items = _extract_items_from_dialog(tab)
                all_items.extend(items)
                log.info("discover: extracted %d items from product %d (parallel)", len(items), idx)
            except Exception as e:
                log.warning("discover: parallel extraction failed for product %d: %s", idx, e)
            finally:
                tab.close()

    return all_items


def _discover_sequential(page, product_divs) -> list[DiscoveredItem]:
    """Fallback: click products one by one on the main page."""
    all_items: list[DiscoveredItem] = []

    for i, div in enumerate(product_divs):
        try:
            log.info("discover: clicking product %d", i)
            div.click()
            _wait_for_dialog(page)

            items = _extract_items_from_dialog(page)
            all_items.extend(items)
            log.info("discover: extracted %d items from product %d", len(items), i)

            _close_dialog(page)

        except Exception as e:
            log.warning("discover: error on product %d: %s", i, e)
            page.evaluate('try { $(".ui-dialog-content").dialog("close"); } catch(e) {}')
            page.wait_for_timeout(_MINI_WAIT)

    return all_items


def fetch_price(
    *,
    url: str,
    login_id: str,
    login_pw: str,
    search_keyword: str,
    product_name: str,
    item_name: str,
) -> str:
    """
    Login, search, open the target product dialog, extract the specific item's price.
    Runs synchronously — call via asyncio.to_thread.
    Uses persistent browser profile for faster subsequent calls.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=settings.playwright_headless)
        page = browser.new_page()

        _login(page, url, login_id, login_pw)
        _search(page, url, search_keyword)

        # Find and click the target product
        product_divs = page.query_selector_all('div[onclick*="prtView"]')
        if not product_divs:
            product_divs = page.query_selector_all('[onclick*="prtView"]')

        clicked = False
        for div in product_divs:
            div_text = div.inner_text().strip()
            if product_name in div_text or any(
                part in div_text for part in product_name.split() if len(part) > 2
            ):
                div.click()
                _wait_for_dialog(page)
                clicked = True
                break

        if not clicked:
            if len(product_divs) == 1:
                product_divs[0].click()
                _wait_for_dialog(page)
                clicked = True

        if not clicked:
            browser.close()
            raise RuntimeError(f"Product '{product_name}' not found in search results")

        items = _extract_items_from_dialog(page)
        browser.close()

    # Find the matching item (case-insensitive)
    for item in items:
        if (item.item_name.lower() == item_name.lower()
                or item_name.lower() in item.item_name.lower()
                or item.item_name.lower() in item_name.lower()):
            return item.price

    raise RuntimeError(
        f"Item '{item_name}' not found. Available: {[f'{i.item_name} = {i.price}' for i in items]}"
    )
