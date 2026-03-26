# B2B Price Monitor Enhancements — Design Spec

**Date:** 2026-03-26
**Scope:** B2B_Price_Monitor app (backend + frontend)

---

## 1. Check Interval Change

Change default `check_interval_seconds` from `3600` (1 hour) to `10800` (3 hours) in `app/config.py`.

No other changes needed — the value is already configurable via `MONITOR_CHECK_INTERVAL_SECONDS` env var.

---

## 2. Vendor Name Field

**Model change:** Add `vendor_name` (Text, nullable) to `TrackedItem`.

Since SQLite is used with `Base.metadata.create_all` (no migration tool), we need to handle the schema change for existing databases. Use `ALTER TABLE` to add the column if it doesn't exist, executed during `init_db()`.

**API changes:**
- Include `vendor_name` in all item responses.
- Accept `vendor_name` in the `POST /items/website` and `POST /items/sheet` create endpoints.
- Accept `vendor_name` in the new edit endpoint (see section 3).

**Frontend:**
- Display vendor name in a muted style next to the item name on each card (e.g., "Item Name — Vendor Name").
- Add vendor name input field to both add-item forms (website and sheet).
- Include vendor name in the edit form.

---

## 3. Edit Tracked Items

**New endpoint:** `PATCH /api/items/{item_id}`

Accepts a JSON body with any subset of editable fields:
- `item_name`, `vendor_name`
- Website fields: `url`, `login_id`, `login_pw`, `search_keyword`, `product_name`, `item_selector`
- Sheet fields: `sheet_url`, `sheet_index`, `cell_range`

Only provided fields are updated. Returns the updated item.

**Pydantic schema:** `ItemUpdate` — all fields optional.

**Frontend:**
- Pencil/edit icon button on each item card (alongside existing pause/delete buttons).
- Clicking edit opens an inline form pre-populated with current values.
- Form shows fields relevant to the item's `source_type` (website or sheet fields).
- Save and Cancel buttons. Save calls `PATCH /api/items/{id}`.
- On success, refreshes item list and closes the edit form.

---

## 4. Daily Price Graph

**New endpoint:** `GET /api/items/{item_id}/daily-prices`

Query `CheckLog` for the item where `status == "success"`, group by date, take the last successful price per day. Return as:
```json
[
  {"date": "2026-03-24", "price": "41,000"},
  {"date": "2026-03-25", "price": "41,000"},
  {"date": "2026-03-26", "price": "43,000"}
]
```

Price values are returned as strings (Korean won formatting). The frontend parses numeric values for charting by stripping non-numeric characters.

**Chart library:** Recharts (`recharts` npm package). Lightweight, React-native, no heavy dependencies.

**Chart spec:**
- Simple `LineChart` with `XAxis` (date), `YAxis` (price in won).
- Data points connected by lines. Dots on each data point.
- Responsive width, fixed ~200px height.
- Tooltip showing exact date and price on hover.

**Frontend UI:**
- A "Graph" toggle button (chart icon) on each item card.
- When toggled on, a chart panel slides/expands below the item card.
- Chart fetches data from `/api/items/{id}/daily-prices` when opened.
- Sits alongside (not replacing) the existing price history and check logs tabs.

---

## 5. Case-Insensitive Item Matching

In `app/fetchers/website.py`, the `fetch_price()` function matches `item_name` against discovered items. Change to case-insensitive comparison:
- Compare `item_name.lower()` against `discovered_item.item_name.lower()`
- Apply to both exact match and substring match paths.

This fixes the "10kg" vs "10KG" mismatch issue.

---

## 6. Item-Not-Found Critical Alert System

### Rationale

When a tracked item disappears from a vendor's listing, it signals the vendor is about to delist or reprice the item. This is a time-sensitive business signal requiring immediate, prominent alerting.

### Backend

**Model change:** Add `alert_status` (String, nullable) to `TrackedItem`.
- `None` = normal state
- `"item_missing"` = item was not found in the vendor's listing

Add `alert_detail` (Text, nullable) to store the list of available items from the error message, so the UI can show what replaced the missing item.

**Checker logic changes** (in `checker.py`):
- When `_check_item()` catches an error containing "not found" (the RuntimeError from website fetcher):
  - Set `item.alert_status = "item_missing"`
  - Set `item.alert_detail` to the available items string from the error
  - Call `notify_item_missing()` (email)
  - Call macOS `notify_item_missing()` notification
- On successful check: reset `item.alert_status = None` and `item.alert_detail = None`.

**New email function:** `notify_item_missing()` in `notifier/email.py`
- Subject: `"ALERT: Item Disappeared — {item_name}"`
- Red-themed HTML template (distinct from price-change green/red)
- Body includes: item name, vendor name, last known price, list of currently available items
- Same SMTP configuration as existing email notifications

**New macOS notification:** In `notifier/macos.py`, add `notify_item_missing()` with urgent-sounding title.

### Frontend

**Item card indicators** when `alert_status == "item_missing"`:
- Red pulsing border around the entire item card (CSS animation)
- Bright red "ITEM MISSING" badge next to the item name
- Items with alerts sorted to the top of the list

**Available items display:**
- Below the alert badge, a collapsible section: "Available items from vendor"
- Shows the list of items currently on the vendor's listing (parsed from `alert_detail`)
- This helps the user see what replaced the missing item and use the edit feature to update

**Top-level alert banner:**
- When any tracked items have `alert_status == "item_missing"`, show a red banner at the top of the page
- Text: "{N} item(s) disappeared from vendor listings"
- Banner links/scrolls to the affected items
- Distinct from the existing blue recent-changes banner

### Alert lifecycle:
1. Check runs → item not found → `alert_status` set to `"item_missing"` → email + macOS notification + UI indicators
2. User edits the item (updates item_name to a valid one) → next successful check → `alert_status` reset to `None` → alerts clear

---

## Summary of All Changes

| Area | File(s) | Change |
|------|---------|--------|
| Config | `config.py` | Default interval 3600 → 10800 |
| Model | `models.py` | Add `vendor_name`, `alert_status`, `alert_detail` to TrackedItem |
| DB migration | `database.py` | ALTER TABLE for new columns on existing DBs |
| API | `routes.py` | New PATCH edit endpoint, new daily-prices endpoint, update create schemas |
| Checker | `checker.py` | Item-missing detection, alert_status management, new notifications |
| Fetcher | `fetchers/website.py` | Case-insensitive item matching |
| Email | `notifier/email.py` | New `notify_item_missing()` function |
| macOS | `notifier/macos.py` | New `notify_item_missing()` function |
| Frontend | `api.ts` | New API functions (edit, daily-prices), updated types |
| Frontend | `App.tsx` | Edit form, vendor name display, graph toggle, alert indicators, alert banner |
| Frontend | `package.json` | Add `recharts` dependency |
