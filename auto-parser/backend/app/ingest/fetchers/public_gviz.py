from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class SheetGrid:
    grid: list[list[str]]
    fetched_via: str


_GVIZ_WRAPPER_RE = re.compile(r"setResponse\((?P<body>.*)\);?\s*$", re.DOTALL)


def _cell(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def _parse_gviz_json(text: str) -> dict[str, Any]:
    """
    GVIZ response is usually:
      /*O_o*/\ngoogle.visualization.Query.setResponse({...});
    """
    m = _GVIZ_WRAPPER_RE.search(text)
    if not m:
        # Sometimes it's raw JSON (rare), try direct parse.
        return json.loads(text)
    return json.loads(m.group("body"))


def _table_to_grid(obj: dict[str, Any]) -> list[list[str]]:
    table = obj.get("table") or {}
    cols = table.get("cols") or []
    rows = table.get("rows") or []

    width = len(cols)
    grid: list[list[str]] = []
    for r in rows:
        cells = r.get("c") or []
        out_row: list[str] = []
        for i in range(width):
            cell = cells[i] if i < len(cells) else None
            if not cell:
                out_row.append("")
                continue
            # "v" is raw value; "f" is formatted.
            out_row.append(_cell(cell.get("f") if cell.get("f") is not None else cell.get("v")))
        # trim trailing blanks for stability
        while out_row and out_row[-1] == "":
            out_row.pop()
        grid.append(out_row)
    return grid


async def fetch_public_gviz(*, sheet_id: str, gid: int, client: httpx.AsyncClient) -> SheetGrid:
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:json&gid={gid}"
    r = await client.get(url, follow_redirects=True, timeout=30)
    r.raise_for_status()
    obj = _parse_gviz_json(r.text)
    grid = _table_to_grid(obj)
    return SheetGrid(grid=grid, fetched_via="gviz_json")

