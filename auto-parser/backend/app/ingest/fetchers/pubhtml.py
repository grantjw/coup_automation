from __future__ import annotations

from dataclasses import dataclass

import httpx
from bs4 import BeautifulSoup
import csv
import io
import re


@dataclass(frozen=True)
class SheetGrid:
    grid: list[list[str]]
    fetched_via: str


def _clean_cell(s: str | None) -> str:
    if s is None:
        return ""
    return str(s).strip()


def _parse_first_table(html: str) -> list[list[str]]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        return []
    grid: list[list[str]] = []
    for tr in table.find_all("tr"):
        row: list[str] = []
        for td in tr.find_all(["td", "th"]):
            row.append(_clean_cell(td.get_text(" ", strip=True)))
        while row and row[-1] == "":
            row.pop()
        grid.append(row)
    return grid


def _parse_csv(text: str) -> list[list[str]]:
    f = io.StringIO(text)
    reader = csv.reader(f)
    grid = [[_clean_cell(c) for c in row] for row in reader]
    return grid


def _get_pub_base(url: str) -> str | None:
    """Extract the base published URL before /pubhtml or /pub."""
    # e.g. https://docs.google.com/spreadsheets/d/e/2PACX-.../pubhtml -> ...
    m = re.match(r'(https://docs\.google\.com/spreadsheets/d/e/[^/]+)', url)
    if m:
        return m.group(1)
    m = re.match(r'(https://docs\.google\.com/spreadsheets/d/[^/]+)', url)
    if m:
        return m.group(1)
    return None


async def fetch_pubhtml(*, url: str, client: httpx.AsyncClient, gid: int | None = None) -> SheetGrid:
    """Fetch a single tab from a published sheet. If gid is given, fetch that specific tab."""
    pub_base = _get_pub_base(url)

    if pub_base:
        # Try CSV export for the specific gid (or default)
        csv_url = f"{pub_base}/pub?output=csv"
        if gid is not None:
            csv_url += f"&gid={gid}"
        r = await client.get(csv_url, follow_redirects=True, timeout=30)
        if r.status_code == 200 and r.text and "<html" not in r.text.lower()[:200]:
            return SheetGrid(grid=_parse_csv(r.text), fetched_via="published_csv")

    # Fallback: fetch the pubhtml page directly
    fetch_url = url
    if gid is not None and pub_base:
        fetch_url = f"{pub_base}/pubhtml?gid={gid}&single=true"

    r = await client.get(fetch_url, follow_redirects=True, timeout=30)
    r.raise_for_status()
    grid = _parse_first_table(r.text)
    return SheetGrid(grid=grid, fetched_via="pubhtml_table")
