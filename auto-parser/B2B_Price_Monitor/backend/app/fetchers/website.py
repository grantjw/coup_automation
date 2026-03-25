"""
Website price fetcher using Playwright.

Handles AdminPlus-style sites where:
1. Login via form (#memid / #admpwd)
2. Search via URL query param (?searchval=...)
3. Products open in a jQuery dialog popup (prtView function)
4. Items with prices are listed in a table inside the dialog
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.config import settings

log = logging.getLogger(__name__)


@dataclass
class DiscoveredItem:
    product_name: str
    item_name: str
    price: str


def _login(page, url: str, login_id: str, login_pw: str) -> None:
    """Login to AdminPlus-style site."""
    # Navigate to base URL (triggers login redirect)
    base_url = re.sub(r"\?.*", "", url)
    log.info("login: navigating to %s", base_url)
    page.goto(base_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2000)

    page.fill("#memid", login_id)
    page.fill("#admpwd", login_pw)
    page.click("button")
    page.wait_for_load_state("domcontentloaded", timeout=30000)
    page.wait_for_timeout(3000)
    log.info("login: logged in, URL=%s", page.url)


def _search(page, url: str, keyword: str) -> None:
    """Navigate to search results."""
    search_url = f"{url}&searchval={keyword}" if "?" in url else f"{url}?searchval={keyword}"
    log.info("search: navigating to %s", search_url)
    page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)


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
            # Check if this row itself is a header (separate cells)
            if len(texts) >= 3 and "제품명" in texts[0] and "공급가" in texts[2]:
                header_found = True
                continue
            continue

        # Data row: [item_name, stock, price, ...]
        if len(texts) >= 3:
            item_name = texts[0].strip()
            # Price is in the 3rd column (공급가), skip stock column
            price_text = texts[2].strip()

            # Skip non-data rows
            if not item_name or item_name == "[자세히보기]":
                continue

            # Clean price
            price_match = re.search(r"[￦₩]?\s*[\d,]+", price_text)
            price = price_match.group(0).strip() if price_match else price_text

            if item_name and price:
                items.append(DiscoveredItem(
                    product_name=product_name,
                    item_name=item_name,
                    price=price,
                ))

    return items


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
    """
    from playwright.sync_api import sync_playwright

    all_items: list[DiscoveredItem] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=settings.playwright_headless)
        page = browser.new_page()

        _login(page, url, login_id, login_pw)
        _search(page, url, search_keyword)

        # Find all product divs with prtView onclick
        product_divs = page.query_selector_all('div[onclick*="prtView"]')
        log.info("discover: found %d product divs", len(product_divs))

        if not product_divs:
            # Fallback: try clicking any element that calls prtView
            product_divs = page.query_selector_all('[onclick*="prtView"]')
            log.info("discover: fallback found %d prtView elements", len(product_divs))

        for i, div in enumerate(product_divs):
            try:
                log.info("discover: clicking product %d", i)
                div.click()
                page.wait_for_timeout(3000)

                items = _extract_items_from_dialog(page)
                all_items.extend(items)
                log.info("discover: extracted %d items from product %d", len(items), i)

                # Close the dialog
                close_btn = page.query_selector('.ui-dialog-titlebar-close')
                if close_btn:
                    close_btn.click()
                    page.wait_for_timeout(500)
                else:
                    # Try the "창닫기" button
                    page.evaluate('try { $("#md_pub").dialog("close"); } catch(e) {}')
                    page.wait_for_timeout(500)

            except Exception as e:
                log.warning("discover: error on product %d: %s", i, e)
                # Try to close any open dialog
                page.evaluate('try { $(".ui-dialog-content").dialog("close"); } catch(e) {}')
                page.wait_for_timeout(500)

        browser.close()

    log.info("discover: found %d total items", len(all_items))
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
            # Check if this product matches by looking at its text content
            div_text = div.inner_text().strip()
            if product_name in div_text or any(
                part in div_text for part in product_name.split() if len(part) > 2
            ):
                div.click()
                page.wait_for_timeout(3000)
                clicked = True
                break

        if not clicked:
            # If only one product, click it
            if len(product_divs) == 1:
                product_divs[0].click()
                page.wait_for_timeout(3000)
                clicked = True

        if not clicked:
            browser.close()
            raise RuntimeError(f"Product '{product_name}' not found in search results")

        items = _extract_items_from_dialog(page)
        browser.close()

    # Find the matching item
    for item in items:
        if item.item_name == item_name or item_name in item.item_name or item.item_name in item_name:
            return item.price

    raise RuntimeError(
        f"Item '{item_name}' not found. Available: {[f'{i.item_name} = {i.price}' for i in items]}"
    )
