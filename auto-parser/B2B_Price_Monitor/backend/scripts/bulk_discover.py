#!/usr/bin/env python3
"""Bulk discover items from multiple vendors and add to Price Compare."""
import asyncio
import json
import sys
import os
import httpx

API = "http://localhost:8099/api/compare"
KEYWORD = "천혜향"
LOGIN_IDS = ["grantjw", "grantjkw"]
PASSWORD = "Gr95an02?"

VENDORS = [
    ("최고집", "https://zain0401.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("마니팜", "https://mp3462.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("팡이", "https://jaehwan0330.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("과일방앗간", "https://cks0644.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("캄므커머스", "https://ehrtnfl20002.adminplus.co.kr/partner/?mod=&actpage=main.ehrtnfl20002"),
    ("산지이음", "https://orangec.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("팜허브", "https://priceit.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("덤덤몰", "https://dumdummall.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
    ("늘푸른우리", "https://hwanggs3.adminplus.co.kr/partner/?mod=product&actpage=prt.list"),
]


async def discover_vendor(client: httpx.AsyncClient, vendor_name: str, url: str) -> tuple[list[dict], str]:
    """Try discovering items with both login IDs. Returns (items, working_login_id)."""
    for login_id in LOGIN_IDS:
        print(f"  Trying login_id={login_id}...", end=" ", flush=True)
        try:
            resp = await client.post(
                f"{API}/discover",
                json={
                    "url": url,
                    "login_id": login_id,
                    "login_pw": PASSWORD,
                    "search_keyword": KEYWORD,
                },
                timeout=120.0,
            )
            if resp.status_code == 200:
                items = resp.json()
                if items:
                    print(f"Found {len(items)} items!")
                    return items, login_id
                else:
                    print("0 items found, trying next login...")
            else:
                print(f"Error {resp.status_code}, trying next login...")
        except Exception as e:
            print(f"Failed: {e}, trying next login...")

    print("  All login attempts failed.")
    return [], LOGIN_IDS[0]


async def add_items(client: httpx.AsyncClient, vendor_name: str, url: str, items: list[dict], login_id: str) -> int:
    """Add discovered items to the compare price table."""
    added = 0
    for item in items:
        try:
            resp = await client.post(
                f"{API}/items/website",
                json={
                    "item_name": item["item_name"],
                    "url": url,
                    "login_id": login_id,
                    "login_pw": PASSWORD,
                    "search_keyword": KEYWORD,
                    "product_name": item["product_name"],
                    "initial_price": item["price"],
                    "vendor_name": vendor_name,
                },
                timeout=30.0,
            )
            if resp.status_code == 200:
                added += 1
            else:
                print(f"    Failed to add '{item['item_name']}': {resp.status_code}")
        except Exception as e:
            print(f"    Failed to add '{item['item_name']}': {e}")
    return added


async def main():
    print("=" * 70)
    print("Bulk Discover — Adding items to Price Compare")
    print(f"Keyword: {KEYWORD}")
    print(f"Vendors: {len(VENDORS)}")
    print("=" * 70)

    async with httpx.AsyncClient() as client:
        # Verify API is up
        try:
            resp = await client.get("http://localhost:8099/api/health", timeout=5.0)
            assert resp.status_code == 200
        except Exception:
            print("ERROR: API not running at localhost:8099. Start the app first.")
            sys.exit(1)

        total_added = 0
        for i, (vendor_name, url) in enumerate(VENDORS, 1):
            print(f"\n[{i}/{len(VENDORS)}] {vendor_name}")
            print(f"  URL: {url}")

            items, working_login = await discover_vendor(client, vendor_name, url)

            if items:
                print(f"  Discovered items (login={working_login}):")
                for item in items:
                    print(f"    - {item['item_name']} = {item['price']}")

                added = await add_items(client, vendor_name, url, items, working_login)
                total_added += added
                print(f"  Added {added}/{len(items)} items to Price Compare")
            else:
                print(f"  No items discovered for {vendor_name}")

        print(f"\n{'=' * 70}")
        print(f"DONE: Added {total_added} total items to Price Compare")
        print(f"{'=' * 70}")


if __name__ == "__main__":
    asyncio.run(main())
