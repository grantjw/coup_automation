# Price Compare Tab — Design Spec

**Date:** 2026-03-28

## Overview

New "Price Compare" tab in B2B Price Monitor. Separate item pool, flat price table sorted by cheapest, persistent named chart panels with Recharts overlays.

## Backend

### Models (new tables)

- `CompareItem` — mirrors TrackedItem: id, item_name, vendor_name, source_type, is_active, last_price, last_checked_at, created_at, website fields, sheet fields. Table: `compare_items`
- `CompareCheckLog` — mirrors CheckLog: id, item_id (FK to CompareItem), status, price_found, error_message, checked_at. Table: `compare_check_logs`
- `ChartPanel` — id, name, created_at. Table: `chart_panels`
- `ChartPanelItem` — join table: panel_id (FK), item_id (FK to CompareItem). Table: `chart_panel_items`

### Config

- `compare_interval_seconds: int = 21600` (6 hours default)
- Env var: `MONITOR_COMPARE_INTERVAL_SECONDS`

### Checker

Separate `compare_periodic_checker()` loop. Same pattern as existing checker but for CompareItem/CompareCheckLog. No notifications.

### API Routes (prefix: `/api/compare`)

Items: GET /items, POST /items/website, POST /items/sheet, PATCH /items/{id}, DELETE /items/{id}, PATCH /items/{id}/toggle, GET /items/{id}/daily-prices, POST /check

Panels: GET /panels, POST /panels, PATCH /panels/{id}, DELETE /panels/{id}, POST /panels/{id}/items, DELETE /panels/{id}/items/{item_id}

### Frontend

New top-level tab "Price Compare" with two sub-views:
1. Price Table — sorted by lowest price, edit/delete/toggle, add forms
2. Chart Panels — named persistent panels, Recharts line overlays, item picker
