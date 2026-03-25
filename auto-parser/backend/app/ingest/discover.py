from __future__ import annotations

import re

import httpx


_GID_RE = re.compile(r'gid=(\d+)')


async def discover_public_gids(*, sheet_id: str, client: httpx.AsyncClient) -> list[int]:
    """
    Discover all tab gids for a publicly readable spreadsheet.

    Strategy: fetch /htmlview which reliably contains gid= links for each tab.
    Falls back to /edit HTML scraping if /htmlview fails.
    """
    gids: set[int] = set()

    # Strategy 1: /htmlview — most reliable for public sheets
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/htmlview"
    try:
        r = await client.get(url, follow_redirects=True, timeout=30)
        if r.status_code == 200:
            for m in _GID_RE.finditer(r.text):
                try:
                    gids.add(int(m.group(1)))
                except Exception:
                    pass
    except Exception:
        pass

    if gids:
        return sorted(gids)

    # Strategy 2: /edit page
    url2 = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    try:
        r = await client.get(url2, follow_redirects=True, timeout=30)
        if r.status_code == 200:
            for m in _GID_RE.finditer(r.text):
                try:
                    gids.add(int(m.group(1)))
                except Exception:
                    pass
    except Exception:
        pass

    return sorted(gids)


async def discover_pubhtml_gids(*, url: str, client: httpx.AsyncClient) -> list[int]:
    """
    Discover tab gids from a published-to-web (/pubhtml) URL.

    The pubhtml page embeds gid= links for each tab in the page HTML.
    """
    gids: set[int] = set()
    try:
        r = await client.get(url, follow_redirects=True, timeout=30)
        if r.status_code == 200:
            for m in _GID_RE.finditer(r.text):
                try:
                    gids.add(int(m.group(1)))
                except Exception:
                    pass
    except Exception:
        pass

    return sorted(gids)
