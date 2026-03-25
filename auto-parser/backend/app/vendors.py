from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Vendor:
    vendor_id: str
    vendor_name: str
    source_url: str
    access_mode: str
    sheet_id: str | None = None
    gids: list[int] | None = None
    all_tabs: bool = False
    hints: dict[str, Any] | None = None


def load_vendors(config_path: str | Path) -> list[Vendor]:
    path = Path(config_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    vendors_raw = data.get("vendors", [])
    vendors: list[Vendor] = []
    for v in vendors_raw:
        vendors.append(
            Vendor(
                vendor_id=str(v["vendor_id"]),
                vendor_name=str(v["vendor_name"]),
                source_url=str(v["source_url"]),
                access_mode=str(v["access_mode"]),
                sheet_id=v.get("sheet_id"),
                gids=v.get("gids"),
                all_tabs=bool(v.get("all_tabs", False)),
                hints=v.get("hints"),
            )
        )
    return vendors


def save_vendors(config_path: str | Path, vendors: list[Vendor]) -> None:
    """Persist vendors list back to YAML."""
    path = Path(config_path)
    records: list[dict[str, Any]] = []
    for v in vendors:
        d = asdict(v)
        # Remove None / empty values for cleaner YAML
        cleaned: dict[str, Any] = {}
        for k, val in d.items():
            if val is None or val == [] or val == {}:
                continue
            if k == "all_tabs" and not val:
                continue
            cleaned[k] = val
        records.append(cleaned)
    data = {"version": 1, "vendors": records}
    path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False), encoding="utf-8")


def parse_sheet_url(url: str) -> dict[str, Any]:
    """Extract sheet_id, gid, and access_mode from a Google Sheets URL or vendor portal URL.

    Returns a dict with keys: sheet_id, gids, access_mode, source_url.
    """
    url = url.strip()
    result: dict[str, Any] = {"source_url": url, "sheet_id": None, "gids": None, "access_mode": "public_csv"}

    # AdminPlus or other login-required vendor portals
    if "adminplus.co.kr" in url:
        # Clean URL: strip rtnurl and other query params, just keep the login page
        clean = re.sub(r'\?.*$', '', url)
        if not clean.endswith('/login.html') and '/partner' in clean:
            clean = re.sub(r'/partner/.*$', '/partner/login.html', clean)
        result["source_url"] = clean
        result["access_mode"] = "web_download"
        return result

    # Published to web: /d/e/2PACX-.../pubhtml
    if "/pubhtml" in url or "/pub?" in url or "/pub " in url or url.endswith("/pub"):
        result["access_mode"] = "pubhtml"
        return result

    # Non-Google-Sheets URLs (login portals, etc.)
    if "docs.google.com/spreadsheets" not in url and "google.com" not in url:
        result["access_mode"] = "web_download"
        return result

    # Standard: /d/{sheet_id}/edit...
    m = re.search(r"/spreadsheets/d/([^/]+)", url)
    if m:
        sid = m.group(1)
        # /d/e/2PACX-... is a published key, not a real sheet_id
        if sid.startswith("e/") or sid.startswith("2PACX"):
            result["access_mode"] = "pubhtml"
            return result
        result["sheet_id"] = sid

    # Extract gid
    gid_match = re.search(r"[?&#]gid=(\d+)", url)
    if gid_match:
        result["gids"] = [int(gid_match.group(1))]
    elif result["sheet_id"]:
        result["gids"] = [0]

    return result


def generate_vendor_id(existing: list[Vendor]) -> str:
    """Generate the next vendor_id like v8, v9, ..."""
    max_num = 0
    for v in existing:
        m = re.match(r"v(\d+)", v.vendor_id)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"v{max_num + 1}"

