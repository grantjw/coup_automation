"""
Fetcher for vendors that require browser login + Excel download.

Supports two login methods:

1) AdminPlus-style (login_method omitted or "credentials"):
  hints:
    login_url: "https://..."
    login_id_selector: "#memid"
    login_pw_selector: "#admpwd"
    login_submit_selector: "button"
    product_list_url: "https://...?mod=product&actpage=prt.list.xxx"
    download_button_selector: "input[value*='엑셀 다운로드']"
    credential_env_id: "VENDOR_X_ID"
    credential_env_pw: "VENDOR_X_PW"

2) Google OAuth (login_method: "google_oauth"):
  Uses a persistent browser profile to keep Google session between runs.
  First run opens a visible browser for the user to complete OAuth manually.
  hints:
    login_method: "google_oauth"
    login_url: "https://example.com/signin"
    google_login_button_selector: "text=google 계정으로 로그인"
    product_list_url: "https://example.com/product"
    download_button_selector: "text=전체 데이터 엑셀 다운로드"
"""

from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import openpyxl

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SheetGrid:
    grid: list[list[str]]
    fetched_via: str


def _clean_cell(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _parse_excel(path: str | Path) -> list[list[str]]:
    """Parse an Excel file (.xlsx/.xls/.csv) into a 2D string grid."""
    p = Path(path)
    ext = p.suffix.lower()

    if ext in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        grids: list[list[str]] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for row in ws.iter_rows():
                cells = [_clean_cell(c.value) for c in row]
                grids.append(cells)
        wb.close()
        return grids
    elif ext == ".xls":
        # Many .xls exports from Korean sites are actually HTML tables
        from bs4 import BeautifulSoup
        text = p.read_text(encoding="utf-8", errors="replace")
        soup = BeautifulSoup(text, "lxml")
        table = soup.find("table")
        if table is None:
            return []
        grid: list[list[str]] = []
        for tr in table.find_all("tr"):
            row: list[str] = []
            for td in tr.find_all(["td", "th"]):
                row.append(_clean_cell(td.get_text(" ", strip=True)))
            grid.append(row)
        return grid
    elif ext == ".csv":
        import csv, io
        text = p.read_text(encoding="utf-8", errors="replace")
        reader = csv.reader(io.StringIO(text))
        return [[_clean_cell(c) for c in row] for row in reader]
    else:
        # Try xlsx first, fall back to HTML-table xls
        try:
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            grids = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                for row in ws.iter_rows():
                    grids.append([_clean_cell(c.value) for c in row])
            wb.close()
            return grids
        except Exception:
            from bs4 import BeautifulSoup
            text = p.read_text(encoding="utf-8", errors="replace")
            soup = BeautifulSoup(text, "lxml")
            table = soup.find("table")
            if table is None:
                return []
            grid = []
            for tr in table.find_all("tr"):
                row = [_clean_cell(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
                grid.append(row)
            return grid


def fetch_web_download(*, hints: dict) -> SheetGrid:
    """
    Use Playwright (headless Chromium) to:
    1) Login to a vendor portal
    2) Navigate to the product list page
    3) Download the Excel file
    4) Parse it into a grid

    This runs synchronously (call via asyncio.to_thread from async context).
    """
    from playwright.sync_api import sync_playwright

    login_url = hints["login_url"]

    # Read credentials: prefer hints (set via UI), fall back to env vars
    login_id = hints.get("login_id") or os.environ.get(hints.get("credential_env_id", ""), "")
    login_pw = hints.get("login_pw") or os.environ.get(hints.get("credential_env_pw", ""), "")

    if not login_id or not login_pw:
        raise RuntimeError(
            "Login credentials not configured. Add them via Manage Vendors in the UI, "
            "or set environment variables in .env"
        )

    id_sel = hints.get("login_id_selector", "#memid")
    pw_sel = hints.get("login_pw_selector", "#admpwd")
    submit_sel = hints.get("login_submit_selector", "button")
    product_list_url = hints.get("product_list_url", "")
    dl_btn_sel = hints.get("download_button_selector", "input[value*='엑셀 다운로드']")

    with tempfile.TemporaryDirectory() as tmpdir:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            # 1) Login
            log.info("web_download: navigating to %s", login_url)
            page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)

            log.info("web_download: filling login form")
            page.fill(id_sel, login_id)
            page.fill(pw_sel, login_pw)
            page.click(submit_sel)
            page.wait_for_load_state("domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)
            log.info("web_download: logged in, URL=%s", page.url)

            # 2) Navigate to product list page
            if product_list_url:
                log.info("web_download: navigating to product list %s", product_list_url)
                page.goto(product_list_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
            log.info("web_download: on product list, URL=%s", page.url)

            # 3) Click download button and capture file
            log.info("web_download: clicking download button '%s'", dl_btn_sel)
            with page.expect_download(timeout=120000) as download_info:
                page.click(dl_btn_sel)

            download = download_info.value
            filename = download.suggested_filename or "download.xlsx"
            dl_path = os.path.join(tmpdir, filename)
            download.save_as(dl_path)
            file_size = os.path.getsize(dl_path)
            log.info("web_download: saved %s (%d bytes)", filename, file_size)

            browser.close()

        # 4) Parse the downloaded file
        grid = _parse_excel(dl_path)
        log.info("web_download: parsed %d rows from %s", len(grid), filename)

    return SheetGrid(grid=grid, fetched_via="web_download")


def fetch_web_download_oauth(*, hints: dict, vendor_id: str) -> SheetGrid:
    """
    Use Playwright with a persistent browser profile to:
    1) Navigate to login page
    2) Click the Google OAuth login button (session persists across runs)
    3) Navigate to the product list page
    4) Download the Excel file
    5) Parse it into a grid

    First run: opens a visible browser so the user can complete Google OAuth.
    Subsequent runs: headless, using the saved session.

    This runs synchronously (call via asyncio.to_thread from async context).
    """
    from playwright.sync_api import sync_playwright

    login_url = hints["login_url"]
    google_btn_sel = hints.get("google_login_button_selector", "text=google 계정으로 로그인")
    product_list_url = hints.get("product_list_url", "")
    dl_btn_sel = hints.get("download_button_selector", "text=전체 데이터 엑셀 다운로드")
    # URL pattern that indicates we're still on the sign-in page
    signin_path = hints.get("signin_path", "/signin")

    # Persistent profile directory
    profile_dir = Path(__file__).resolve().parents[3] / "data" / "browser_profiles" / vendor_id
    profile_dir.mkdir(parents=True, exist_ok=True)

    # Determine if this is a first run (no saved profile data)
    has_profile = any(profile_dir.iterdir())
    headless = has_profile  # headed on first run, headless after

    log.info(
        "web_download_oauth: vendor=%s, profile=%s, headless=%s",
        vendor_id, profile_dir, headless,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                str(profile_dir),
                headless=headless,
                accept_downloads=True,
                args=["--disable-blink-features=AutomationControlled"],
            )
            page = context.pages[0] if context.pages else context.new_page()

            # 1) Navigate to login page
            log.info("web_download_oauth: navigating to %s", login_url)
            page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3000)

            # 2) Check if we need to log in
            if signin_path in page.url:
                log.info("web_download_oauth: on sign-in page, attempting Google OAuth")

                if headless:
                    # Session expired — need interactive login again
                    context.close()
                    log.info("web_download_oauth: session expired, relaunching headed for login")
                    context = p.chromium.launch_persistent_context(
                        str(profile_dir),
                        headless=False,
                        accept_downloads=True,
                        args=["--disable-blink-features=AutomationControlled"],
                    )
                    page = context.pages[0] if context.pages else context.new_page()
                    page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(3000)

                # Click the Google login button
                page.click(google_btn_sel, timeout=15000)
                log.info("web_download_oauth: clicked Google login button, waiting for auth...")

                # Wait for the user to complete OAuth (up to 120s)
                # After auth, the URL should change away from the sign-in page
                page.wait_for_url(
                    lambda url: signin_path not in url,
                    timeout=120000,
                )
                page.wait_for_timeout(3000)
                log.info("web_download_oauth: logged in, URL=%s", page.url)
            else:
                log.info("web_download_oauth: already authenticated, URL=%s", page.url)

            # 3) Navigate to product list page
            if product_list_url:
                log.info("web_download_oauth: navigating to product list %s", product_list_url)
                page.goto(product_list_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
            log.info("web_download_oauth: on product list, URL=%s", page.url)

            # 4) Click download button and capture file
            log.info("web_download_oauth: clicking download button '%s'", dl_btn_sel)
            with page.expect_download(timeout=120000) as download_info:
                page.click(dl_btn_sel, timeout=15000)

            download = download_info.value
            filename = download.suggested_filename or "download.xlsx"
            dl_path = os.path.join(tmpdir, filename)
            download.save_as(dl_path)
            file_size = os.path.getsize(dl_path)
            log.info("web_download_oauth: saved %s (%d bytes)", filename, file_size)

            context.close()

        # 5) Parse the downloaded file
        grid = _parse_excel(dl_path)
        log.info("web_download_oauth: parsed %d rows from %s", len(grid), filename)

    return SheetGrid(grid=grid, fetched_via="web_download_oauth")
