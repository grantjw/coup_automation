from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse


_SHEET_ID_RE = re.compile(r"/spreadsheets/d/(?P<id>[^/]+)/")


@dataclass(frozen=True)
class ParsedSheetUrl:
    source_url: str
    sheet_id: str | None
    gid: str | None


def parse_sheet_url(url: str) -> ParsedSheetUrl:
    """
    Supports:
    - https://docs.google.com/spreadsheets/d/{sheetId}/edit?gid=...#gid=...
    - .../edit?usp=sharing
    - published-to-web: https://docs.google.com/spreadsheets/d/e/{pubId}/pubhtml
    """
    u = urlparse(url)
    sheet_id = None
    m = _SHEET_ID_RE.search(url)
    if m:
        sheet_id = m.group("id")

    qs = parse_qs(u.query)
    gid = None
    if "gid" in qs and qs["gid"]:
        gid = qs["gid"][0]
    else:
        # sometimes gid only appears in fragment
        if u.fragment.startswith("gid="):
            gid = u.fragment.split("gid=")[-1].split("&")[0]

    return ParsedSheetUrl(source_url=url, sheet_id=sheet_id, gid=gid)


def build_sheet_row_link(*, sheet_id: str | None, gid: str | None, row_number: int | None, fallback_url: str) -> str:
    if not sheet_id or not gid or not row_number:
        return fallback_url
    # A{row} is a reasonable anchor that works in the editor view.
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit#gid={gid}&range=A{row_number}"

