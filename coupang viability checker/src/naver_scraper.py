"""Naver DataLab Shopping Insight scraper.

Navigates to the Shopping Insight category page, selects 식품 > 농산물 > 과일,
and extracts up to 500 popular search keywords.

DOM structure (verified from live page dump):
- Category dropdowns: div.set_period.category > div.select > span.select_btn
  - 1st dropdown options: a.option[data-cid] (식품 = 50000006)
  - 2nd dropdown: subcategories (농산물, etc.)
  - Possible 3rd dropdown for 과일
- Search button: a.btn_submit > span "조회하기"
- Keyword list: ul.rank_top1000_list > li > a.link_text
  - Rank: span.rank_top1000_num
  - Keyword: text after the rank span
- Pagination: div.top1000_btn_area, pages "1/25" (20 per page)
"""

import asyncio
import os
import re

from playwright.async_api import async_playwright, Page, TimeoutError as PwTimeout

from src.config import (
    NAVER_DATALAB_URL,
    TOP_N_KEYWORDS_NAVER,
    PAGE_LOAD_TIMEOUT,
    LOG_DIR,
)
from src.utils import random_delay, setup_logging, now_iso, create_incognito_context
from src.storage import save_keywords_csv, insert_keywords, init_database

logger = setup_logging("naver_scraper")


async def scrape_naver_keywords(top_n: int = TOP_N_KEYWORDS_NAVER) -> list[dict]:
    """Main entry point. Scrapes top N fruit keywords from Naver DataLab.

    Returns list of {"rank": int, "keyword": str, "scraped_at": str}.
    """
    logger.info(f"Starting Naver DataLab scraping for top {top_n} keywords")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await create_incognito_context(browser)
        page = await context.new_page()

        try:
            logger.info(f"Navigating to {NAVER_DATALAB_URL}")
            await page.goto(NAVER_DATALAB_URL, wait_until="networkidle",
                            timeout=PAGE_LOAD_TIMEOUT)
            await random_delay(2, 3)

            # Navigate through category tree
            await _navigate_to_fruit_category(page)
            await random_delay(1, 2)

            # Click the search/inquiry button
            await _click_search_button(page)
            await random_delay(2, 4)

            # Extract keywords with pagination
            keywords = await _extract_keywords_with_pagination(page, top_n)

            logger.info(f"Successfully extracted {len(keywords)} keywords")
            return keywords

        except Exception as e:
            logger.error(f"Naver scraping failed: {e}")
            await _dump_page_html(page, "naver_error")
            raise
        finally:
            await context.close()
            await browser.close()


async def _navigate_to_fruit_category(page: Page):
    """Select categories: 식품 > 농산물 > 과일.

    The page has a form row with label "분야" containing category dropdowns.
    Each dropdown is: div.select > span.select_btn (click to open) > ul.select_list > li > a.option
    """
    logger.info("Navigating category tree: 식품 > 농산물 > 과일")

    # The category area is inside div.set_period.category within the first
    # section's form. There are multiple div.select elements for each level.
    category_area = page.locator("div.set_period.category").first

    # --- Level 1: Select "식품" ---
    # Click the first dropdown button to open it
    first_dropdown_btn = category_area.locator("div.select").first.locator("span.select_btn")
    await first_dropdown_btn.click()
    logger.info("Opened 1st-level category dropdown")
    await random_delay(0.5, 1)

    # Click "식품" option (data-cid="50000006")
    food_option = category_area.locator('a.option[data-cid="50000006"]')
    if await food_option.count() == 0:
        # Fallback: search by text
        food_option = category_area.locator("a.option:has-text('식품')").first
    await food_option.click()
    logger.info("Selected '식품' (Level 1)")
    await random_delay(1, 2)

    # --- Level 2: Select "농산물" ---
    # After selecting 식품, the 2nd dropdown should update with subcategories.
    # The 2nd div.select in the category area is the 2nd-level dropdown.
    second_dropdown_btn = category_area.locator("div.select").nth(1).locator("span.select_btn")
    await second_dropdown_btn.click()
    logger.info("Opened 2nd-level category dropdown")
    await random_delay(0.5, 1)

    agri_option = category_area.locator("div.select").nth(1).locator("a.option:has-text('농산물')").first
    if await agri_option.count() == 0:
        # Dump to debug
        await _dump_page_html(page, "naver_no_agriculture")
        # Try broader search
        agri_option = page.locator("a.option:has-text('농산물')").first
    await agri_option.click()
    logger.info("Selected '농산물' (Level 2)")
    await random_delay(1, 2)

    # --- Level 3: Select "과일" (if a 3rd dropdown appears) ---
    third_dropdown = category_area.locator("div.select").nth(2)
    if await third_dropdown.count() > 0:
        third_dropdown_btn = third_dropdown.locator("span.select_btn")
        if await third_dropdown_btn.count() > 0:
            await third_dropdown_btn.click()
            logger.info("Opened 3rd-level category dropdown")
            await random_delay(0.5, 1)

            fruit_option = third_dropdown.locator("a.option:has-text('과일')").first
            if await fruit_option.count() > 0:
                await fruit_option.click()
                logger.info("Selected '과일' (Level 3)")
                await random_delay(1, 2)
            else:
                logger.info("No '과일' option in 3rd level, may not be needed")
    else:
        logger.info("No 3rd-level dropdown present")


async def _click_search_button(page: Page):
    """Click the '조회하기' button (a.btn_submit)."""
    logger.info("Clicking '조회하기' button")

    # The page has multiple sections with btn_submit. We want the first one
    # in the keyword insights section (the top section of the page).
    search_btn = page.locator("a.btn_submit").first
    await search_btn.click()

    # Wait for the keyword list to load
    try:
        await page.wait_for_selector("ul.rank_top1000_list", timeout=15000)
        logger.info("Keyword results loaded")
    except PwTimeout:
        logger.warning("Keyword list didn't appear after clicking search. Dumping page.")
        await _dump_page_html(page, "naver_after_search")
        # It may already be loaded from the default category
        pass


async def _extract_keywords_with_pagination(page: Page, top_n: int) -> list[dict]:
    """Extract keywords from ul.rank_top1000_list with pagination.

    Each page shows 20 keywords. Pagination info is like "1/25".
    """
    keywords = []
    scraped_at = now_iso()

    # Check if keyword list exists
    keyword_list = page.locator("ul.rank_top1000_list")
    if await keyword_list.count() == 0:
        logger.warning("No keyword list found on page")
        await _dump_page_html(page, "naver_no_keywords")
        return keywords

    # Get pagination info
    page_info = page.locator("span.page_info")
    total_pages = 1
    if await page_info.count() > 0:
        info_text = await page_info.first.inner_text()
        # Format: "1/25"
        match = re.search(r"(\d+)/(\d+)", info_text)
        if match:
            total_pages = int(match.group(2))
            logger.info(f"Pagination: {total_pages} pages")

    pages_needed = min(total_pages, (top_n + 19) // 20)  # 20 items per page
    logger.info(f"Will scrape {pages_needed} pages to get {top_n} keywords")

    for page_num in range(pages_needed):
        if len(keywords) >= top_n:
            break

        # Extract keywords from current page
        items = page.locator("ul.rank_top1000_list li")
        count = await items.count()
        logger.debug(f"Page {page_num + 1}: {count} items")

        for i in range(count):
            if len(keywords) >= top_n:
                break

            try:
                item = items.nth(i)
                link = item.locator("a.link_text").first

                # Get rank number from span.rank_top1000_num
                rank_el = link.locator("span.rank_top1000_num").first
                rank_text = (await rank_el.inner_text()).strip() if await rank_el.count() > 0 else ""

                # Get full link text and remove the rank number
                full_text = (await link.inner_text()).strip()

                if rank_text:
                    rank = int(rank_text)
                    keyword = full_text.replace(rank_text, "", 1).strip()
                else:
                    rank = len(keywords) + 1
                    keyword = full_text.strip()

                if keyword:
                    keywords.append({
                        "rank": rank,
                        "keyword": keyword,
                        "scraped_at": scraped_at,
                    })
            except Exception as e:
                logger.debug(f"Failed to extract keyword at page {page_num+1}, index {i}: {e}")
                continue

        logger.info(f"Page {page_num + 1}/{pages_needed}: total keywords so far = {len(keywords)}")

        # Navigate to next page if needed
        if page_num < pages_needed - 1:
            navigated = await _go_to_next_page(page)
            if not navigated:
                logger.info("Could not navigate to next page. Stopping.")
                break
            await random_delay(1, 2)

    return keywords[:top_n]


async def _go_to_next_page(page: Page) -> bool:
    """Click the next page button in the keyword pagination.

    The pagination area (div.top1000_btn_area) has navigation buttons.
    Look for a "next" button or the next page number link.
    """
    try:
        # Look for a next button (>) in the pagination area
        btn_area = page.locator("div.top1000_btn_area")
        if await btn_area.count() == 0:
            return False

        # Try next button (often class like btn_next, btn_page_next, etc.)
        next_btn = btn_area.locator("a.btn_page_next, a[class*='next']").first
        if await next_btn.count() > 0:
            await next_btn.click()
            await random_delay(0.5, 1)
            return True

        # Try clicking the ">" or "다음" text link
        next_link = btn_area.locator("a:has-text('>')").first
        if await next_link.count() > 0:
            await next_link.click()
            await random_delay(0.5, 1)
            return True

        next_link = btn_area.locator("a:has-text('다음')").first
        if await next_link.count() > 0:
            await next_link.click()
            await random_delay(0.5, 1)
            return True

        # Try clicking any button/link that isn't the current page
        all_links = btn_area.locator("a")
        link_count = await all_links.count()
        for i in range(link_count):
            link = all_links.nth(i)
            text = (await link.inner_text()).strip()
            cls = await link.get_attribute("class") or ""
            # Look for a forward navigation button
            if "next" in cls.lower() or text in (">", ">>", "다음"):
                await link.click()
                await random_delay(0.5, 1)
                return True

        logger.warning("No next page button found in pagination area")
        # Dump pagination area for debugging
        btn_html = await btn_area.first.inner_html()
        logger.debug(f"Pagination HTML: {btn_html[:500]}")
        return False

    except Exception as e:
        logger.warning(f"Error navigating to next page: {e}")
        return False


async def _dump_page_html(page: Page, prefix: str):
    """Save current page HTML to logs for debugging."""
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, f"{prefix}_{now_iso().replace(':', '-')}.html")
    try:
        html = await page.content()
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"Page HTML dumped to {path}")
    except Exception as e:
        logger.error(f"Failed to dump page HTML: {e}")


async def run_naver_scraper(top_n: int = TOP_N_KEYWORDS_NAVER) -> list[dict]:
    """Run the Naver scraper end-to-end: scrape, save CSV, save SQLite."""
    init_database()
    keywords = await scrape_naver_keywords(top_n)

    if keywords:
        save_keywords_csv(keywords)
        insert_keywords(keywords)
        logger.info(f"Saved {len(keywords)} keywords to CSV and SQLite")
    else:
        logger.warning("No keywords were scraped!")

    return keywords
