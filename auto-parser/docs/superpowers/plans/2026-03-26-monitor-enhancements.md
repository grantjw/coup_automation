# B2B Price Monitor Enhancements — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add vendor names, item editing, daily price graphs, 3-hour check intervals, case-insensitive matching, and a critical item-missing alert system to the B2B Price Monitor.

**Architecture:** Backend changes to models/schemas/routes/checker with new columns added via ALTER TABLE migration. Frontend adds edit forms, Recharts graph panels, and a red alert system for missing items. Email and macOS notifications extended for item-missing alerts.

**Tech Stack:** Python/FastAPI, SQLAlchemy async, SQLite, React 18, TypeScript, Tailwind CSS, Recharts

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `B2B_Price_Monitor/backend/app/config.py` | Modify | Change default interval |
| `B2B_Price_Monitor/backend/app/models.py` | Modify | Add 3 new columns to TrackedItem |
| `B2B_Price_Monitor/backend/app/migrate.py` | Modify | Add ALTER TABLE for new columns |
| `B2B_Price_Monitor/backend/app/api/schemas.py` | Modify | Add ItemUpdate schema, update response/create schemas |
| `B2B_Price_Monitor/backend/app/api/routes.py` | Modify | Add PATCH edit + GET daily-prices endpoints |
| `B2B_Price_Monitor/backend/app/checker.py` | Modify | Item-missing detection, alert_status management |
| `B2B_Price_Monitor/backend/app/fetchers/website.py` | Modify | Case-insensitive item matching |
| `B2B_Price_Monitor/backend/app/notifier/email.py` | Modify | Add notify_item_missing() |
| `B2B_Price_Monitor/backend/app/notifier/macos.py` | Modify | Add notify_item_missing() |
| `B2B_Price_Monitor/frontend/package.json` | Modify | Add recharts dependency |
| `B2B_Price_Monitor/frontend/src/api.ts` | Modify | New types, new API functions |
| `B2B_Price_Monitor/frontend/src/App.tsx` | Modify | Edit form, vendor display, graph, alerts |

---

### Task 1: Config — Change Default Check Interval

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/config.py:10`

- [ ] **Step 1: Change the default interval**

In `B2B_Price_Monitor/backend/app/config.py`, change line 10:

```python
# Before:
check_interval_seconds: int = 3600  # 1 hour

# After:
check_interval_seconds: int = 10800  # 3 hours
```

- [ ] **Step 2: Commit**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser
git add B2B_Price_Monitor/backend/app/config.py
git commit -m "feat(monitor): change default check interval from 1hr to 3hr"
```

---

### Task 2: Model — Add New Columns to TrackedItem

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/models.py:10-35`

- [ ] **Step 1: Add vendor_name, alert_status, alert_detail columns**

In `B2B_Price_Monitor/backend/app/models.py`, add three new columns to the TrackedItem class. Insert after `created_at` (line 19) and before the website fields comment (line 21):

```python
class TrackedItem(Base):
    __tablename__ = "tracked_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_name = Column(Text, nullable=False)
    source_type = Column(String(20), nullable=False)  # "website" or "google_sheet"
    is_active = Column(Boolean, default=True, nullable=False)
    last_price = Column(Text, nullable=True)
    last_checked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    vendor_name = Column(Text, nullable=True)
    alert_status = Column(String(20), nullable=True)  # null = normal, "item_missing"
    alert_detail = Column(Text, nullable=True)  # available items list when missing

    # Website fields
    url = Column(Text, nullable=True)
    # ... rest unchanged
```

- [ ] **Step 2: Commit**

```bash
git add B2B_Price_Monitor/backend/app/models.py
git commit -m "feat(monitor): add vendor_name, alert_status, alert_detail columns to TrackedItem"
```

---

### Task 3: Migration — ALTER TABLE for Existing Databases

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/migrate.py`

- [ ] **Step 1: Add column migration logic**

Replace `B2B_Price_Monitor/backend/app/migrate.py` with:

```python
import asyncio
import logging
from sqlalchemy import text
from app.db import engine
from app.models import Base

log = logging.getLogger(__name__)

# Columns to add to existing tables (table, column_name, column_type)
_NEW_COLUMNS = [
    ("tracked_items", "vendor_name", "TEXT"),
    ("tracked_items", "alert_status", "VARCHAR(20)"),
    ("tracked_items", "alert_detail", "TEXT"),
]


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Add columns that may not exist yet (SQLite ALTER TABLE)
    async with engine.begin() as conn:
        for table, col, col_type in _NEW_COLUMNS:
            try:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                log.info("migrate: added column %s.%s", table, col)
            except Exception:
                pass  # column already exists

    print("Database initialized.")


if __name__ == "__main__":
    asyncio.run(init_db())
```

- [ ] **Step 2: Commit**

```bash
git add B2B_Price_Monitor/backend/app/migrate.py
git commit -m "feat(monitor): add ALTER TABLE migration for new columns"
```

---

### Task 4: Schemas — Update Pydantic Models

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/api/schemas.py`

- [ ] **Step 1: Add vendor_name to create schemas, add ItemUpdate, update TrackedItemResponse**

Replace `B2B_Price_Monitor/backend/app/api/schemas.py` with:

```python
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel


# --- Request schemas ---

class WebsiteItemCreate(BaseModel):
    item_name: str
    url: str
    login_id: str
    login_pw: str
    search_keyword: str
    product_name: str
    item_selector: str | None = None
    initial_price: str | None = None
    vendor_name: str | None = None


class SheetItemCreate(BaseModel):
    item_name: str
    sheet_url: str
    sheet_index: int = 3  # 0-based, 4th sheet = index 3
    cell_range: str  # e.g. "E434:F434"
    vendor_name: str | None = None


class ItemUpdate(BaseModel):
    """Partial update — only provided fields are applied."""
    item_name: str | None = None
    vendor_name: str | None = None
    url: str | None = None
    login_id: str | None = None
    login_pw: str | None = None
    search_keyword: str | None = None
    product_name: str | None = None
    item_selector: str | None = None
    sheet_url: str | None = None
    sheet_index: int | None = None
    cell_range: str | None = None


class DiscoverRequest(BaseModel):
    url: str
    login_id: str
    login_pw: str
    search_keyword: str


# --- Response schemas ---

class TrackedItemResponse(BaseModel):
    id: int
    item_name: str
    source_type: str
    is_active: bool
    last_price: str | None
    last_checked_at: datetime | None
    created_at: datetime
    vendor_name: str | None = None
    alert_status: str | None = None
    alert_detail: str | None = None

    # Website fields
    url: str | None = None
    login_id: str | None = None
    search_keyword: str | None = None
    product_name: str | None = None

    # Sheet fields
    sheet_url: str | None = None
    sheet_index: int | None = None
    cell_range: str | None = None

    model_config = {"from_attributes": True}


class PriceHistoryResponse(BaseModel):
    id: int
    item_id: int
    old_price: str | None
    new_price: str
    changed_at: datetime

    model_config = {"from_attributes": True}


class CheckLogResponse(BaseModel):
    id: int
    item_id: int
    status: str
    price_found: str | None
    error_message: str | None
    checked_at: datetime

    model_config = {"from_attributes": True}


class DiscoveredItemResponse(BaseModel):
    product_name: str
    item_name: str
    price: str


class DailyPricePoint(BaseModel):
    date: str  # YYYY-MM-DD
    price: str
```

- [ ] **Step 2: Commit**

```bash
git add B2B_Price_Monitor/backend/app/api/schemas.py
git commit -m "feat(monitor): add ItemUpdate schema, vendor_name, alert fields, DailyPricePoint"
```

---

### Task 5: API — Add Edit Endpoint and Daily Prices Endpoint

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/api/routes.py`

- [ ] **Step 1: Add imports for new schemas**

In `routes.py`, update the schemas import (line 13-21) to include `ItemUpdate` and `DailyPricePoint`:

```python
from app.api.schemas import (
    CheckLogResponse,
    DailyPricePoint,
    DiscoveredItemResponse,
    DiscoverRequest,
    ItemUpdate,
    PriceHistoryResponse,
    SheetItemCreate,
    TrackedItemResponse,
    WebsiteItemCreate,
)
```

- [ ] **Step 2: Add vendor_name to website create endpoint**

In the `add_website_item` function (line 37-55), add `vendor_name` to the TrackedItem constructor:

```python
@router.post("/items/website", response_model=TrackedItemResponse)
async def add_website_item(body: WebsiteItemCreate, db: AsyncSession = Depends(get_db)):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    item = TrackedItem(
        item_name=body.item_name,
        source_type="website",
        url=body.url,
        login_id=body.login_id,
        login_pw=body.login_pw,
        search_keyword=body.search_keyword,
        product_name=body.product_name,
        item_selector=body.item_selector,
        last_price=body.initial_price,
        last_checked_at=now if body.initial_price else None,
        vendor_name=body.vendor_name,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item
```

- [ ] **Step 3: Add vendor_name to sheet create endpoint**

In the `add_sheet_item` function (line 58-70), add `vendor_name`:

```python
@router.post("/items/sheet", response_model=TrackedItemResponse)
async def add_sheet_item(body: SheetItemCreate, db: AsyncSession = Depends(get_db)):
    item = TrackedItem(
        item_name=body.item_name,
        source_type="google_sheet",
        sheet_url=body.sheet_url,
        sheet_index=body.sheet_index,
        cell_range=body.cell_range,
        vendor_name=body.vendor_name,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item
```

- [ ] **Step 4: Add PATCH edit endpoint**

Add this new endpoint after the `toggle_item` endpoint (after line 90):

```python
@router.patch("/items/{item_id}", response_model=TrackedItemResponse)
async def update_item(item_id: int, body: ItemUpdate, db: AsyncSession = Depends(get_db)):
    item = await db.get(TrackedItem, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await db.commit()
    await db.refresh(item)
    return item
```

- [ ] **Step 5: Add GET daily-prices endpoint**

Add this new endpoint after the check logs endpoint (after line 114). This needs additional imports. Add `from sqlalchemy import func` at the top of the file alongside existing sqlalchemy imports:

```python
from sqlalchemy import func, select
```

Then add the endpoint:

```python
@router.get("/items/{item_id}/daily-prices", response_model=list[DailyPricePoint])
async def get_daily_prices(item_id: int, db: AsyncSession = Depends(get_db)):
    """Return one price data point per day from successful check logs."""
    result = await db.execute(
        select(CheckLog)
        .where(CheckLog.item_id == item_id, CheckLog.status == "success")
        .order_by(CheckLog.checked_at.asc())
    )
    logs = result.scalars().all()

    # Group by date, take last successful price per day
    daily: dict[str, str] = {}
    for log_entry in logs:
        date_str = log_entry.checked_at.strftime("%Y-%m-%d")
        if log_entry.price_found:
            daily[date_str] = log_entry.price_found

    return [DailyPricePoint(date=d, price=p) for d, p in daily.items()]
```

- [ ] **Step 6: Commit**

```bash
git add B2B_Price_Monitor/backend/app/api/routes.py
git commit -m "feat(monitor): add PATCH edit endpoint and GET daily-prices endpoint"
```

---

### Task 6: Case-Insensitive Item Matching in Website Fetcher

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/fetchers/website.py:232-233`

- [ ] **Step 1: Fix the item matching comparison**

In `B2B_Price_Monitor/backend/app/fetchers/website.py`, change the matching logic at line 232-233 from:

```python
    for item in items:
        if item.item_name == item_name or item_name in item.item_name or item.item_name in item_name:
            return item.price
```

to:

```python
    for item in items:
        if (item.item_name.lower() == item_name.lower()
                or item_name.lower() in item.item_name.lower()
                or item.item_name.lower() in item_name.lower()):
            return item.price
```

- [ ] **Step 2: Commit**

```bash
git add B2B_Price_Monitor/backend/app/fetchers/website.py
git commit -m "fix(monitor): case-insensitive item name matching in website fetcher"
```

---

### Task 7: Item-Missing Detection in Checker

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/checker.py`

- [ ] **Step 1: Add imports for missing-item notifications**

Add to the imports at the top of `checker.py`:

```python
from app.notifier.macos import notify_price_change, notify_item_missing as macos_notify_missing
from app.notifier.email import notify_price_change as email_price_change, notify_item_missing as email_notify_missing
```

(Replace the existing two import lines for macos and email.)

- [ ] **Step 2: Update check_all_items to detect item-missing errors and set alert_status**

Replace the entire `check_all_items` function with:

```python
async def check_all_items() -> None:
    """Check prices for all active tracked items."""
    async with async_session() as db:
        result = await db.execute(
            select(TrackedItem).where(TrackedItem.is_active.is_(True))
        )
        items = result.scalars().all()

    log.info("checker: checking %d active items", len(items))

    for item in items:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                await _check_item(item)
                break
            except Exception as e:
                log.error(
                    "checker: item '%s' attempt %d/%d failed: %s",
                    item.item_name, attempt, MAX_RETRIES, e,
                )
                if attempt == MAX_RETRIES:
                    error_msg = str(e)
                    await _log_check(item.id, status="error", error_message=error_msg)

                    # Detect item-missing errors
                    if "not found" in error_msg.lower():
                        await _set_item_missing(item, error_msg)
                else:
                    await asyncio.sleep(5)
```

- [ ] **Step 3: Add _set_item_missing helper function**

Add after the `_log_check` function:

```python
async def _set_item_missing(item: TrackedItem, error_msg: str) -> None:
    """Mark an item as missing and fire alerts."""
    async with async_session() as db:
        db_item = await db.get(TrackedItem, item.id)
        if not db_item:
            return
        db_item.alert_status = "item_missing"
        db_item.alert_detail = error_msg
        await db.commit()

    log.warning("checker: ITEM MISSING — '%s' (vendor: %s)", item.item_name, item.vendor_name or "unknown")

    macos_notify_missing(
        item_name=item.item_name,
        vendor_name=item.vendor_name or "Unknown vendor",
        last_price=item.last_price or "N/A",
    )
    email_notify_missing(
        item_name=item.item_name,
        vendor_name=item.vendor_name or "Unknown vendor",
        last_price=item.last_price or "N/A",
        detail=error_msg,
    )
```

- [ ] **Step 4: Clear alert_status on successful check**

In the `_check_item` function, after updating the item's `last_price` and `last_checked_at` (around lines 87-88), add the alert reset:

```python
    # Update the item
    async with async_session() as db:
        db_item = await db.get(TrackedItem, item.id)
        db_item.last_price = new_price
        db_item.last_checked_at = now
        db_item.alert_status = None
        db_item.alert_detail = None

        # Log the check
        # ... rest unchanged
```

- [ ] **Step 5: Commit**

```bash
git add B2B_Price_Monitor/backend/app/checker.py
git commit -m "feat(monitor): detect item-missing errors and set alert_status with notifications"
```

---

### Task 8: Notifications — Add Item-Missing Functions

**Files:**
- Modify: `B2B_Price_Monitor/backend/app/notifier/macos.py`
- Modify: `B2B_Price_Monitor/backend/app/notifier/email.py`

- [ ] **Step 1: Add notify_item_missing to macos.py**

Add this function at the end of `B2B_Price_Monitor/backend/app/notifier/macos.py`:

```python
def notify_item_missing(*, item_name: str, vendor_name: str, last_price: str) -> None:
    """Send an urgent notification when an item disappears from vendor listing."""
    send_notification(
        title="ALERT: Item Disappeared!",
        subtitle=f"{vendor_name} — {item_name}",
        message=f"Last price: {last_price}. Vendor may delist or reprice!",
    )
```

- [ ] **Step 2: Add notify_item_missing to email.py**

Add this function at the end of `B2B_Price_Monitor/backend/app/notifier/email.py`:

```python
def notify_item_missing(*, item_name: str, vendor_name: str, last_price: str, detail: str) -> None:
    if not _is_configured():
        return

    sender = settings.email_from or settings.smtp_user
    recipients = [addr.strip() for addr in settings.email_to.split(",") if addr.strip()]
    if not recipients:
        return

    subject = f"ALERT: Item Disappeared — {item_name}"

    html = f"""\
<div style="font-family: -apple-system, sans-serif; max-width: 480px; margin: 0 auto; padding: 20px;">
  <h2 style="color: #cc0000; margin-bottom: 4px;">Item Disappeared from Vendor</h2>
  <p style="color: #666; margin-top: 0;">This item is no longer on the vendor's listing. The vendor may be about to delist or reprice it.</p>
  <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Item:</strong> {item_name}
      </td>
    </tr>
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Vendor:</strong> {vendor_name}
      </td>
    </tr>
    <tr>
      <td style="padding: 8px 12px; background: #fee; border-bottom: 1px solid #fcc;">
        <strong>Last Known Price:</strong> {last_price}
      </td>
    </tr>
  </table>
  <details style="margin: 16px 0;">
    <summary style="cursor: pointer; color: #666; font-size: 13px;">Available items from vendor</summary>
    <pre style="background: #f5f5f5; padding: 12px; border-radius: 4px; font-size: 11px; overflow-x: auto; white-space: pre-wrap;">{detail}</pre>
  </details>
  <p style="color: #999; font-size: 12px;">
    <a href="http://localhost:{settings.server_port}" style="color: #cc0000; font-weight: bold;">Open Dashboard</a>
  </p>
</div>"""

    plain = f"ALERT: Item Disappeared\\nItem: {item_name}\\nVendor: {vendor_name}\\nLast Price: {last_price}\\n\\nDetail: {detail}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.starttls()
            if settings.smtp_user and settings.smtp_password:
                server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(sender, recipients, msg.as_string())
        log.info("item-missing email sent to %s: %s", recipients, subject)
    except Exception as e:
        log.error("failed to send item-missing email: %s", e)
```

- [ ] **Step 3: Commit**

```bash
git add B2B_Price_Monitor/backend/app/notifier/macos.py B2B_Price_Monitor/backend/app/notifier/email.py
git commit -m "feat(monitor): add item-missing notifications for macOS and email"
```

---

### Task 9: Frontend — Install Recharts and Update Types/API

**Files:**
- Modify: `B2B_Price_Monitor/frontend/package.json`
- Modify: `B2B_Price_Monitor/frontend/src/api.ts`

- [ ] **Step 1: Install recharts**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser/B2B_Price_Monitor/frontend
npm install recharts
```

- [ ] **Step 2: Update api.ts — add new fields and functions**

Replace `B2B_Price_Monitor/frontend/src/api.ts` with:

```typescript
const BASE = '/api';

async function request<T>(path: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json();
}

export interface TrackedItem {
  id: number;
  item_name: string;
  source_type: 'website' | 'google_sheet';
  is_active: boolean;
  last_price: string | null;
  last_checked_at: string | null;
  created_at: string;
  vendor_name?: string | null;
  alert_status?: string | null;
  alert_detail?: string | null;
  url?: string;
  login_id?: string;
  search_keyword?: string;
  product_name?: string;
  sheet_url?: string;
  sheet_index?: number;
  cell_range?: string;
}

export interface PriceHistory {
  id: number;
  item_id: number;
  old_price: string | null;
  new_price: string;
  changed_at: string;
}

export interface CheckLog {
  id: number;
  item_id: number;
  status: string;
  price_found: string | null;
  error_message: string | null;
  checked_at: string;
}

export interface RecentChange {
  id: number;
  item_id: number;
  item_name: string;
  old_price: string | null;
  new_price: string;
  changed_at: string;
}

export interface DiscoveredItem {
  product_name: string;
  item_name: string;
  price: string;
}

export interface DailyPricePoint {
  date: string;
  price: string;
}

export const api = {
  getItems: () => request<TrackedItem[]>('/items'),

  getRecentChanges: () => request<RecentChange[]>('/recent-changes'),

  addWebsiteItem: (data: {
    item_name: string;
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
    product_name: string;
    initial_price?: string;
    vendor_name?: string;
  }) => request<TrackedItem>('/items/website', { method: 'POST', body: JSON.stringify(data) }),

  addSheetItem: (data: {
    item_name: string;
    sheet_url: string;
    sheet_index: number;
    cell_range: string;
    vendor_name?: string;
  }) => request<TrackedItem>('/items/sheet', { method: 'POST', body: JSON.stringify(data) }),

  updateItem: (id: number, data: Record<string, unknown>) =>
    request<TrackedItem>(`/items/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),

  deleteItem: (id: number) => request<{ ok: boolean }>(`/items/${id}`, { method: 'DELETE' }),

  toggleItem: (id: number) => request<{ ok: boolean; is_active: boolean }>(`/items/${id}/toggle`, { method: 'PATCH' }),

  getHistory: (id: number) => request<PriceHistory[]>(`/items/${id}/history`),

  getLogs: (id: number) => request<CheckLog[]>(`/items/${id}/logs`),

  getDailyPrices: (id: number) => request<DailyPricePoint[]>(`/items/${id}/daily-prices`),

  triggerCheck: () => request<{ ok: boolean }>('/check', { method: 'POST' }),

  discover: (data: {
    url: string;
    login_id: string;
    login_pw: string;
    search_keyword: string;
  }) => request<DiscoveredItem[]>('/discover', { method: 'POST', body: JSON.stringify(data) }),
};
```

- [ ] **Step 3: Commit**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser
git add B2B_Price_Monitor/frontend/package.json B2B_Price_Monitor/frontend/package-lock.json B2B_Price_Monitor/frontend/src/api.ts
git commit -m "feat(monitor): install recharts, add new API types and functions"
```

---

### Task 10: Frontend — Complete UI Overhaul (App.tsx)

**Files:**
- Modify: `B2B_Price_Monitor/frontend/src/App.tsx`

This is the largest task. Replace the entire `App.tsx` with the updated version that includes all UI changes: vendor names, edit forms, price graphs, and the item-missing alert system.

- [ ] **Step 1: Replace App.tsx**

Replace `B2B_Price_Monitor/frontend/src/App.tsx` with:

```tsx
import { useState, useEffect, useCallback, useRef } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { api, TrackedItem, PriceHistory, CheckLog, DiscoveredItem, RecentChange, DailyPricePoint } from './api';

type Tab = 'items' | 'add-website' | 'add-sheet';

const POLL_INTERVAL = 30_000;

function formatDate(s: string | null) {
  if (!s) return '—';
  const d = new Date(s);
  return d.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' });
}

function timeAgo(s: string): string {
  const diff = Date.now() - new Date(s).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function parsePrice(s: string): number {
  return Number(s.replace(/[^0-9]/g, '')) || 0;
}

export default function App() {
  const [tab, setTab] = useState<Tab>('items');
  const [items, setItems] = useState<TrackedItem[]>([]);
  const [recentChanges, setRecentChanges] = useState<RecentChange[]>([]);
  const [error, setError] = useState('');
  const pollRef = useRef<ReturnType<typeof setInterval>>();

  const refresh = useCallback(async () => {
    try {
      const [itemsData, changesData] = await Promise.all([
        api.getItems(),
        api.getRecentChanges(),
      ]);
      setItems(itemsData);
      setRecentChanges(changesData);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
    pollRef.current = setInterval(refresh, POLL_INTERVAL);
    return () => clearInterval(pollRef.current);
  }, [refresh]);

  const missingItems = items.filter(i => i.alert_status === 'item_missing');

  return (
    <div className="min-h-screen bg-gray-900 text-gray-100">
      <header className="bg-gray-800 border-b border-gray-700 px-6 py-4">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <h1 className="text-xl font-bold">B2B Price Monitor</h1>
          <div className="flex gap-2">
            <button
              onClick={() => { api.triggerCheck(); setError('Check started — results will appear shortly'); setTimeout(() => { setError(''); refresh(); }, 3000); }}
              className="px-3 py-1.5 bg-green-700 hover:bg-green-600 rounded text-sm"
            >
              Check Now
            </button>
            <button onClick={refresh} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
              Refresh
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto p-6">
        {error && (
          <div className="mb-4 p-3 bg-yellow-900/50 border border-yellow-700 rounded text-yellow-200 text-sm">
            {error}
          </div>
        )}

        {/* Item-missing alert banner */}
        {missingItems.length > 0 && (
          <div className="mb-4 p-4 bg-red-900/40 border-2 border-red-500 rounded-lg animate-pulse">
            <div className="flex items-center gap-2 mb-1">
              <span className="text-red-400 font-bold text-sm">
                ALERT: {missingItems.length} item(s) disappeared from vendor listings
              </span>
            </div>
            <div className="text-red-300 text-xs space-y-0.5">
              {missingItems.map(i => (
                <div key={i.id}>{i.vendor_name ? `${i.vendor_name} — ` : ''}{i.item_name}</div>
              ))}
            </div>
          </div>
        )}

        {/* Recent changes banner */}
        {recentChanges.length > 0 && tab === 'items' && (
          <RecentChangesBanner changes={recentChanges} />
        )}

        {/* Tab bar */}
        <div className="flex gap-1 mb-6 border-b border-gray-700 pb-2">
          {([
            ['items', 'Tracked Items'],
            ['add-website', '+ Website'],
            ['add-sheet', '+ Google Sheet'],
          ] as const).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key as Tab)}
              className={`px-4 py-2 rounded-t text-sm ${
                tab === key ? 'bg-gray-700 text-white' : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === 'items' && <ItemList items={items} recentChanges={recentChanges} onRefresh={refresh} />}
        {tab === 'add-website' && <AddWebsite onAdded={() => { setTab('items'); refresh(); }} />}
        {tab === 'add-sheet' && <AddSheet onAdded={() => { setTab('items'); refresh(); }} />}
      </main>
    </div>
  );
}

// --- Recent Changes Banner ---

function RecentChangesBanner({ changes }: { changes: RecentChange[] }) {
  const [collapsed, setCollapsed] = useState(false);
  const recent = changes.filter(c => Date.now() - new Date(c.changed_at).getTime() < 86400000);
  if (recent.length === 0) return null;

  return (
    <div className="mb-4 bg-blue-900/30 border border-blue-700/50 rounded-lg overflow-hidden">
      <div
        className="flex items-center justify-between px-4 py-2 cursor-pointer hover:bg-blue-900/40"
        onClick={() => setCollapsed(!collapsed)}
      >
        <div className="flex items-center gap-2">
          <span className="text-blue-400 text-sm font-semibold">
            Price Changes ({recent.length})
          </span>
          <span className="text-xs text-gray-500">last 24h</span>
        </div>
        <span className="text-gray-500 text-xs">{collapsed ? 'show' : 'hide'}</span>
      </div>
      {!collapsed && (
        <div className="px-4 pb-3 space-y-1">
          {recent.map((c) => (
            <div key={c.id} className="flex items-center gap-3 text-sm">
              <span className="text-gray-500 text-xs w-16 flex-shrink-0">{timeAgo(c.changed_at)}</span>
              <span className="flex-1 truncate">{c.item_name}</span>
              <span className="font-mono text-red-400 line-through text-xs">{c.old_price}</span>
              <span className="text-gray-500">→</span>
              <span className="font-mono text-green-400">{c.new_price}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// --- Item List ---

function ItemList({ items, recentChanges, onRefresh }: { items: TrackedItem[]; recentChanges: RecentChange[]; onRefresh: () => void }) {
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);

  const changeMap = new Map<number, RecentChange>();
  for (const c of recentChanges) {
    if (Date.now() - new Date(c.changed_at).getTime() < 86400000) {
      if (!changeMap.has(c.item_id)) changeMap.set(c.item_id, c);
    }
  }

  if (items.length === 0) {
    return <p className="text-gray-500 text-center py-12">No tracked items yet. Add one above.</p>;
  }

  // Sort: missing items first, then by created_at
  const sorted = [...items].sort((a, b) => {
    if (a.alert_status === 'item_missing' && b.alert_status !== 'item_missing') return -1;
    if (b.alert_status === 'item_missing' && a.alert_status !== 'item_missing') return 1;
    return 0;
  });

  return (
    <div className="space-y-3">
      {sorted.map((item) => {
        const change = changeMap.get(item.id);
        const isMissing = item.alert_status === 'item_missing';
        return (
          <div
            key={item.id}
            className={`bg-gray-800 rounded-lg border-2 ${
              isMissing
                ? 'border-red-500 shadow-[0_0_15px_rgba(239,68,68,0.3)] animate-pulse'
                : change
                  ? 'border-yellow-600/60'
                  : 'border-gray-700'
            }`}
          >
            <div
              className="p-4 flex items-center justify-between cursor-pointer"
              onClick={() => setExpandedId(expandedId === item.id ? null : item.id)}
            >
              <div className="flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className={`w-2 h-2 rounded-full ${item.is_active ? 'bg-green-500' : 'bg-gray-500'}`} />
                  <span className="font-medium">{item.item_name}</span>
                  {item.vendor_name && (
                    <span className="text-xs text-gray-400">— {item.vendor_name}</span>
                  )}
                  <span className="text-xs text-gray-500 bg-gray-700 px-2 py-0.5 rounded">
                    {item.source_type === 'website' ? 'Website' : 'Sheet'}
                  </span>
                  {isMissing && (
                    <span className="text-xs bg-red-600 text-white px-2 py-0.5 rounded font-bold">
                      ITEM MISSING
                    </span>
                  )}
                  {change && !isMissing && (
                    <span className="text-xs bg-yellow-800/80 text-yellow-200 px-2 py-0.5 rounded font-medium animate-pulse">
                      CHANGED {timeAgo(change.changed_at)}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-sm text-gray-400">
                  Price: <span className="text-white font-mono">{item.last_price || '—'}</span>
                  {change && (
                    <span className="ml-2 text-xs">
                      <span className="text-red-400 line-through font-mono">{change.old_price}</span>
                      <span className="text-gray-500 mx-1">→</span>
                      <span className="text-green-400 font-mono">{change.new_price}</span>
                    </span>
                  )}
                  <span className="mx-2">|</span>
                  Last check: {formatDate(item.last_checked_at)}
                </div>
              </div>
              <div className="flex gap-2" onClick={(e) => e.stopPropagation()}>
                <button
                  onClick={() => setEditingId(editingId === item.id ? null : item.id)}
                  className="px-2 py-1 text-xs rounded bg-blue-800 hover:bg-blue-700"
                >
                  Edit
                </button>
                <button
                  onClick={() => api.toggleItem(item.id).then(onRefresh)}
                  className={`px-2 py-1 text-xs rounded ${item.is_active ? 'bg-yellow-800 hover:bg-yellow-700' : 'bg-green-800 hover:bg-green-700'}`}
                >
                  {item.is_active ? 'Pause' : 'Resume'}
                </button>
                <button
                  onClick={() => { if (confirm('Delete this item?')) api.deleteItem(item.id).then(onRefresh); }}
                  className="px-2 py-1 text-xs rounded bg-red-900 hover:bg-red-800"
                >
                  Delete
                </button>
              </div>
            </div>

            {/* Edit form */}
            {editingId === item.id && (
              <EditItemForm item={item} onSaved={() => { setEditingId(null); onRefresh(); }} onCancel={() => setEditingId(null)} />
            )}

            {/* Missing items detail */}
            {isMissing && item.alert_detail && (
              <MissingItemDetail detail={item.alert_detail} />
            )}

            {expandedId === item.id && <ItemDetail item={item} />}
          </div>
        );
      })}
    </div>
  );
}

// --- Missing Item Detail ---

function MissingItemDetail({ detail }: { detail: string }) {
  const [show, setShow] = useState(false);

  // Parse available items from the error message
  // Format: "Item 'X' not found. Available: ['item1 = price1', 'item2 = price2']"
  let availableItems: string[] = [];
  const match = detail.match(/Available:\s*\[([^\]]+)\]/);
  if (match) {
    availableItems = match[1].split("', '").map(s => s.replace(/^'|'$/g, ''));
  }

  return (
    <div className="border-t border-red-800/50 px-4 py-3 bg-red-900/20">
      <button
        onClick={() => setShow(!show)}
        className="text-xs text-red-300 hover:text-red-200"
      >
        {show ? 'Hide' : 'Show'} available items from vendor ({availableItems.length})
      </button>
      {show && availableItems.length > 0 && (
        <div className="mt-2 space-y-1">
          {availableItems.map((item, i) => (
            <div key={i} className="text-xs text-red-200/80 font-mono">{item}</div>
          ))}
        </div>
      )}
    </div>
  );
}

// --- Edit Item Form ---

function EditItemForm({ item, onSaved, onCancel }: { item: TrackedItem; onSaved: () => void; onCancel: () => void }) {
  const [fields, setFields] = useState<Record<string, string>>({
    item_name: item.item_name || '',
    vendor_name: item.vendor_name || '',
    ...(item.source_type === 'website'
      ? {
          url: item.url || '',
          login_id: item.login_id || '',
          search_keyword: item.search_keyword || '',
          product_name: item.product_name || '',
        }
      : {
          sheet_url: item.sheet_url || '',
          sheet_index: String((item.sheet_index ?? 0) + 1),
          cell_range: item.cell_range || '',
        }),
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      const data: Record<string, unknown> = { ...fields };
      // Convert sheet_index back to 0-based
      if (item.source_type === 'google_sheet' && data.sheet_index) {
        data.sheet_index = Math.max(0, parseInt(data.sheet_index as string) - 1);
      }
      await api.updateItem(item.id, data);
      onSaved();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const fieldLabels: Record<string, string> = {
    item_name: 'Item Name',
    vendor_name: 'Vendor Name',
    url: 'URL',
    login_id: 'Login ID',
    search_keyword: 'Search Keyword',
    product_name: 'Product Name',
    sheet_url: 'Sheet URL',
    sheet_index: 'Sheet Tab (1-based)',
    cell_range: 'Cell Range',
  };

  return (
    <div className="border-t border-gray-700 p-4 bg-gray-800/50">
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(fields).map(([key, val]) => (
          <div key={key} className={key === 'item_name' || key === 'url' || key === 'sheet_url' ? 'col-span-2' : ''}>
            <label className="block text-xs text-gray-400 mb-1">{fieldLabels[key] || key}</label>
            <input
              className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-1.5 text-sm"
              value={val}
              onChange={(e) => setFields(prev => ({ ...prev, [key]: e.target.value }))}
            />
          </div>
        ))}
      </div>
      {error && <p className="text-red-400 text-xs mt-2">{error}</p>}
      <div className="flex gap-2 mt-3">
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-3 py-1.5 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 rounded text-sm"
        >
          {saving ? 'Saving...' : 'Save'}
        </button>
        <button onClick={onCancel} className="px-3 py-1.5 bg-gray-700 hover:bg-gray-600 rounded text-sm">
          Cancel
        </button>
      </div>
    </div>
  );
}

// --- Item Detail (expanded) ---

function ItemDetail({ item }: { item: TrackedItem }) {
  const [history, setHistory] = useState<PriceHistory[]>([]);
  const [logs, setLogs] = useState<CheckLog[]>([]);
  const [view, setView] = useState<'history' | 'logs'>('history');
  const [showGraph, setShowGraph] = useState(false);
  const [dailyPrices, setDailyPrices] = useState<DailyPricePoint[]>([]);

  useEffect(() => {
    api.getHistory(item.id).then(setHistory);
    api.getLogs(item.id).then(setLogs);
  }, [item.id]);

  useEffect(() => {
    if (showGraph) {
      api.getDailyPrices(item.id).then(setDailyPrices);
    }
  }, [showGraph, item.id]);

  const chartData = dailyPrices.map(p => ({
    date: p.date,
    price: parsePrice(p.price),
    label: p.price,
  }));

  return (
    <div className="border-t border-gray-700 p-4">
      <div className="text-xs text-gray-500 mb-3">
        {item.source_type === 'website' ? (
          <>URL: {item.url} | Search: {item.search_keyword} | Product: {item.product_name}</>
        ) : (
          <>Sheet: {item.sheet_url} | Tab: {(item.sheet_index ?? 0) + 1} | Range: {item.cell_range}</>
        )}
      </div>

      <div className="flex gap-2 mb-3">
        <button
          onClick={() => setView('history')}
          className={`text-xs px-3 py-1 rounded ${view === 'history' ? 'bg-blue-800' : 'bg-gray-700'}`}
        >
          Price History ({history.length})
        </button>
        <button
          onClick={() => setView('logs')}
          className={`text-xs px-3 py-1 rounded ${view === 'logs' ? 'bg-blue-800' : 'bg-gray-700'}`}
        >
          Check Logs ({logs.length})
        </button>
        <button
          onClick={() => setShowGraph(!showGraph)}
          className={`text-xs px-3 py-1 rounded ${showGraph ? 'bg-purple-800' : 'bg-gray-700'}`}
        >
          {showGraph ? 'Hide Graph' : 'Show Graph'}
        </button>
      </div>

      {/* Daily Price Graph */}
      {showGraph && (
        <div className="mb-4 bg-gray-900 rounded-lg p-3 border border-gray-700">
          {chartData.length < 2 ? (
            <p className="text-gray-500 text-xs text-center py-4">Not enough data for graph (need at least 2 days).</p>
          ) : (
            <ResponsiveContainer width="100%" height={200}>
              <LineChart data={chartData}>
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 10, fill: '#9ca3af' }}
                  tickFormatter={(v: string) => v.slice(5)} // MM-DD
                />
                <YAxis
                  tick={{ fontSize: 10, fill: '#9ca3af' }}
                  tickFormatter={(v: number) => `${(v / 1000).toFixed(0)}k`}
                  width={45}
                />
                <Tooltip
                  contentStyle={{ backgroundColor: '#1f2937', border: '1px solid #374151', borderRadius: '8px', fontSize: '12px' }}
                  labelStyle={{ color: '#9ca3af' }}
                  formatter={(value: number, _name: string, props: any) => [props.payload.label, 'Price']}
                />
                <Line
                  type="monotone"
                  dataKey="price"
                  stroke="#8b5cf6"
                  strokeWidth={2}
                  dot={{ fill: '#8b5cf6', r: 3 }}
                  activeDot={{ r: 5 }}
                />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      )}

      {view === 'history' && (
        history.length === 0 ? (
          <p className="text-gray-500 text-xs">No price changes recorded yet.</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-700">
                <th className="text-left py-1">Date</th>
                <th className="text-left py-1">Old Price</th>
                <th className="text-left py-1">New Price</th>
              </tr>
            </thead>
            <tbody>
              {history.map((h) => (
                <tr key={h.id} className="border-b border-gray-800">
                  <td className="py-1">{formatDate(h.changed_at)}</td>
                  <td className="py-1 font-mono text-red-400">{h.old_price}</td>
                  <td className="py-1 font-mono text-green-400">{h.new_price}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}

      {view === 'logs' && (
        logs.length === 0 ? (
          <p className="text-gray-500 text-xs">No check logs yet.</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 border-b border-gray-700">
                <th className="text-left py-1">Date</th>
                <th className="text-left py-1">Status</th>
                <th className="text-left py-1">Price</th>
                <th className="text-left py-1">Error</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id} className="border-b border-gray-800">
                  <td className="py-1">{formatDate(l.checked_at)}</td>
                  <td className={`py-1 ${l.status === 'success' ? 'text-green-400' : 'text-red-400'}`}>{l.status}</td>
                  <td className="py-1 font-mono">{l.price_found || '—'}</td>
                  <td className="py-1 text-red-400 truncate max-w-[200px]">{l.error_message || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}
    </div>
  );
}

// --- Add Website Item ---

function AddWebsite({ onAdded }: { onAdded: () => void }) {
  const [url, setUrl] = useState('');
  const [loginId, setLoginId] = useState('');
  const [loginPw, setLoginPw] = useState('');
  const [keyword, setKeyword] = useState('');
  const [vendorName, setVendorName] = useState('');
  const [discovering, setDiscovering] = useState(false);
  const [discovered, setDiscovered] = useState<DiscoveredItem[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const [addProgress, setAddProgress] = useState('');

  const handleDiscover = async () => {
    setError('');
    setDiscovering(true);
    setSelected(new Set());
    try {
      const items = await api.discover({ url, login_id: loginId, login_pw: loginPw, search_keyword: keyword });
      setDiscovered(items);
      if (items.length === 0) setError('No items found. Check your URL, credentials, and search keyword.');
    } catch (e: any) {
      setError(e.message);
    } finally {
      setDiscovering(false);
    }
  };

  const toggleItem = (index: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  const toggleAll = () => {
    if (selected.size === discovered.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(discovered.map((_, i) => i)));
    }
  };

  const handleTrackSelected = async () => {
    if (selected.size === 0) return;
    setAdding(true);
    setError('');
    let added = 0;
    try {
      for (const idx of Array.from(selected).sort((a, b) => a - b)) {
        const item = discovered[idx];
        setAddProgress(`Adding ${added + 1}/${selected.size}: ${item.item_name}`);
        await api.addWebsiteItem({
          item_name: item.item_name,
          url,
          login_id: loginId,
          login_pw: loginPw,
          search_keyword: keyword,
          product_name: item.product_name,
          initial_price: item.price,
          vendor_name: vendorName || undefined,
        });
        added++;
      }
      onAdded();
    } catch (e: any) {
      setError(`Added ${added}/${selected.size}, then failed: ${e.message}`);
      if (added > 0) onAdded();
    } finally {
      setAdding(false);
      setAddProgress('');
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Website Item</h2>
      <p className="text-sm text-gray-400">Enter login credentials and search keyword to discover items.</p>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="block text-xs text-gray-400 mb-1">URL</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={url} onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.adminplus.co.kr/partner/?mod=product&actpage=prt.list"
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Search Keyword</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={keyword} onChange={(e) => setKeyword(e.target.value)}
            placeholder="천혜향"
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Login ID</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={loginId} onChange={(e) => setLoginId(e.target.value)}
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Password</label>
          <input
            type="password"
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={loginPw} onChange={(e) => setLoginPw(e.target.value)}
          />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Vendor Name (optional)</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={vendorName} onChange={(e) => setVendorName(e.target.value)}
            placeholder="e.g. 제주 과일 농장"
          />
        </div>
      </div>

      <button
        onClick={handleDiscover}
        disabled={discovering || !url || !loginId || !loginPw || !keyword}
        className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm"
      >
        {discovering ? 'Discovering...' : 'Discover Items'}
      </button>

      {error && <p className="text-red-400 text-sm">{error}</p>}

      {discovered.length > 0 && (
        <div>
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-sm font-semibold">
              Found {discovered.length} items — select items to track:
            </h3>
            <div className="flex items-center gap-3">
              <button
                onClick={toggleAll}
                className="text-xs text-blue-400 hover:text-blue-300"
              >
                {selected.size === discovered.length ? 'Deselect All' : 'Select All'}
              </button>
              {selected.size > 0 && (
                <span className="text-xs text-gray-400">{selected.size} selected</span>
              )}
            </div>
          </div>
          <div className="space-y-1 max-h-96 overflow-y-auto">
            {discovered.map((item, i) => (
              <div
                key={i}
                onClick={() => !adding && toggleItem(i)}
                className={`flex items-center gap-3 p-3 bg-gray-800 border rounded cursor-pointer ${
                  selected.has(i) ? 'border-blue-500 bg-blue-900/20' : 'border-gray-700 hover:border-gray-600'
                }`}
              >
                <input
                  type="checkbox"
                  checked={selected.has(i)}
                  onChange={() => toggleItem(i)}
                  onClick={(e) => e.stopPropagation()}
                  className="w-4 h-4 accent-blue-500 flex-shrink-0"
                />
                <div className="flex-1 min-w-0">
                  <div className="text-sm">{item.item_name}</div>
                  <div className="text-xs text-gray-500">{item.product_name}</div>
                </div>
                <div className="text-sm font-mono text-green-400 flex-shrink-0">{item.price}</div>
              </div>
            ))}
          </div>

          {selected.size > 0 && (
            <button
              onClick={handleTrackSelected}
              disabled={adding}
              className="mt-3 px-4 py-2 bg-green-700 hover:bg-green-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm font-medium"
            >
              {adding ? addProgress || 'Adding...' : `Track ${selected.size} Item${selected.size > 1 ? 's' : ''}`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// --- Add Google Sheet Item ---

function AddSheet({ onAdded }: { onAdded: () => void }) {
  const [itemName, setItemName] = useState('');
  const [sheetUrl, setSheetUrl] = useState('');
  const [sheetIndex, setSheetIndex] = useState(3);
  const [cellRange, setCellRange] = useState('E434:F434');
  const [vendorName, setVendorName] = useState('');
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);

  const handleAdd = async () => {
    setError('');
    setAdding(true);
    try {
      await api.addSheetItem({
        item_name: itemName,
        sheet_url: sheetUrl,
        sheet_index: sheetIndex,
        cell_range: cellRange,
        vendor_name: vendorName || undefined,
      });
      onAdded();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">Add Google Sheet Item</h2>
      <p className="text-sm text-gray-400">Track a price from a public Google Sheet.</p>

      <div className="grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Item Name</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={itemName} onChange={(e) => setItemName(e.target.value)}
            placeholder="Item display name"
          />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Google Sheet URL</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={sheetUrl} onChange={(e) => setSheetUrl(e.target.value)}
            placeholder="https://docs.google.com/spreadsheets/d/..."
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Sheet Tab (1-based)</label>
          <input
            type="number" min={1}
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={sheetIndex + 1}
            onChange={(e) => setSheetIndex(Math.max(0, parseInt(e.target.value || '1') - 1))}
          />
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-1">Cell Range (e.g. E434:F434)</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={cellRange} onChange={(e) => setCellRange(e.target.value)}
            placeholder="E434:F434"
          />
        </div>
        <div className="col-span-2">
          <label className="block text-xs text-gray-400 mb-1">Vendor Name (optional)</label>
          <input
            className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
            value={vendorName} onChange={(e) => setVendorName(e.target.value)}
            placeholder="e.g. 농산물 도매 시장"
          />
        </div>
      </div>

      <button
        onClick={handleAdd}
        disabled={adding || !itemName || !sheetUrl || !cellRange}
        className="px-4 py-2 bg-blue-700 hover:bg-blue-600 disabled:bg-gray-700 disabled:text-gray-500 rounded text-sm"
      >
        {adding ? 'Adding...' : 'Add Item'}
      </button>

      {error && <p className="text-red-400 text-sm">{error}</p>}
    </div>
  );
}
```

- [ ] **Step 2: Build the frontend to verify compilation**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser/B2B_Price_Monitor/frontend
npm run build
```

Expected: Build succeeds with no TypeScript errors.

- [ ] **Step 3: Commit**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser
git add B2B_Price_Monitor/frontend/src/App.tsx
git commit -m "feat(monitor): complete UI overhaul — vendor names, edit forms, price graphs, missing-item alerts"
```

---

### Task 11: Build and Verify

- [ ] **Step 1: Build frontend**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser/B2B_Price_Monitor/frontend
npm run build
```

- [ ] **Step 2: Quick-verify backend starts**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser/B2B_Price_Monitor/backend
python -c "from app.models import TrackedItem; print('vendor_name' in [c.name for c in TrackedItem.__table__.columns])"
```

Expected: `True`

- [ ] **Step 3: Verify API schemas**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser/B2B_Price_Monitor/backend
python -c "from app.api.schemas import ItemUpdate, DailyPricePoint, TrackedItemResponse; print('Schemas OK')"
```

Expected: `Schemas OK`

- [ ] **Step 4: Commit built frontend**

```bash
cd /Users/ab180/conductor/workspaces/coup_automation/wellington/auto-parser
git add B2B_Price_Monitor/frontend/dist/
git commit -m "build: rebuild frontend dist"
```
