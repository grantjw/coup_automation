from __future__ import annotations

import csv
import io
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class SheetGrid:
    grid: list[list[str]]
    fetched_via: str


def _clean_cell(x: str | None) -> str:
    if x is None:
        return ""
    return str(x).strip()


def _parse_csv(text: str) -> list[list[str]]:
    # Google CSV export is generally RFC4180-ish.
    f = io.StringIO(text)
    reader = csv.reader(f)
    return [[_clean_cell(c) for c in row] for row in reader]


async def fetch_public_csv(*, sheet_id: str, gid: int, client: httpx.AsyncClient) -> SheetGrid:
    """
    Tries a couple of public endpoints. One often works even if the other fails.
    """
    candidates = [
        (f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}", "export_csv"),
        (f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&gid={gid}", "gviz_csv"),
    ]

    last_err: Exception | None = None
    for url, mode in candidates:
        try:
            r = await client.get(url, follow_redirects=True, timeout=30)
            r.raise_for_status()
            text = r.text
            grid = _parse_csv(text)
            return SheetGrid(grid=grid, fetched_via=mode)
        except Exception as e:
            last_err = e
            continue

    raise RuntimeError(f"public_csv fetch failed for sheet_id={sheet_id} gid={gid}: {last_err}")

