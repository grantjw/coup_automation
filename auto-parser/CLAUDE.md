# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Two related B2B price tools for Korean agricultural products:

1. **B2B Price Finder** (root) — Ingests vendor price lists from Google Sheets into SQLite, provides fuzzy search with Korean text normalization.
2. **B2B Price Monitor** (`B2B_Price_Monitor/`) — Tracks specific item prices hourly via website scraping (Playwright) or Google Sheets, sends macOS notifications on changes.

Both are standalone FastAPI + React apps sharing no code at runtime.

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, async SQLAlchemy + aiosqlite (SQLite)
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS
- **Scraping**: Playwright (headless Chromium) — not Selenium
- **Google Sheets**: gviz API (public), Google Sheets API v4 (private/service account)
- **Text**: rapidfuzz for fuzzy matching, custom Korean normalization

## Development Commands

### B2B Price Finder (root app)

```bash
bash setup.sh              # First-time: venv, deps, DB migration, npm install
bash scripts/dev.sh        # Backend :8000 + Frontend :5173 (auto-reload)
bash scripts/refresh.sh    # Manual vendor data refresh via CLI
bash start.command         # macOS app mode: :8001/:5180, auto-refresh every 2hr
```

### B2B Price Monitor

```bash
cd B2B_Price_Monitor
bash scripts/dev.sh              # Backend :8099 + Frontend :5174
bash scripts/install-service.sh  # Install macOS LaunchAgent (persistent background)
bash scripts/uninstall-service.sh
```

### Playwright setup (required for website scraping)

```bash
python -m playwright install chromium
```

## Architecture

### Price Finder — Data Pipeline

`vendors.yaml` → Fetcher (public_csv/gviz/pubhtml/api_private/web_download) → Parser (heuristic header detection) → SQLite (`price_rows`, `raw_grid_rows`) → Search API (fuzzy match + normalize)

- **Vendor config**: `backend/vendors.yaml` — add vendors here with access_mode, gids, hints
- **Fetchers**: `backend/app/ingest/fetchers/` — one module per access mode
- **Parser**: `backend/app/parser/heuristic.py` — detects header rows and maps columns automatically
- **Search**: `backend/app/search/matcher.py` + `backend/app/text/normalize.py`
- **Background refresh**: asyncio task in `main.py` lifespan, default 2hr interval

### Price Monitor — Check Loop

TrackedItem (DB) → Fetcher (website or sheets) → Compare with last_price → Notify if changed

- **Website fetcher** (`B2B_Price_Monitor/backend/app/fetchers/website.py`): Handles AdminPlus sites — login via `#memid`/`#admpwd`, search via URL param, click product to open jQuery dialog, extract item/price table from `#md_pub` dialog
- **Sheets fetcher** (`B2B_Price_Monitor/backend/app/fetchers/sheets.py`): Uses gviz CSV export with gid-based tab selection; discovers gids via `/htmlview`
- **Checker** (`B2B_Price_Monitor/backend/app/checker.py`): Hourly asyncio loop with retry (2 attempts per item)
- **Notifications**: macOS native via `osascript` (`notifier/macos.py`)

### Frontend (both apps)

Single-file React apps (`App.tsx`) with Tailwind. Vite proxies `/api` to the backend. No routing library — tab-based navigation via state.

## Port Assignments

| App | Backend | Frontend |
|-----|---------|----------|
| Price Finder (dev) | 8000 | 5173 |
| Price Finder (app) | 8001 | 5180 |
| Price Monitor | 8099 | 5174 |

## Environment Variables

Set in `.env` at repo root. See `config/example.env` for template.

- `GOOGLE_SERVICE_ACCOUNT_JSON` — path to service account JSON for private sheets
- `ADMINPLUS_V9_ID` / `ADMINPLUS_V9_PW` — AdminPlus login credentials
- `MONITOR_CHECK_INTERVAL_SECONDS` — Monitor check interval (default 3600)
- `MONITOR_SERVER_PORT` — Monitor backend port (default 8099)
- `AUTO_REFRESH_INTERVAL_SECONDS` — Finder refresh interval (default 7200)

## Key Patterns

- All scraping runs synchronously via `asyncio.to_thread()` (Playwright sync API)
- SQLite databases are auto-created on startup via `Base.metadata.create_all` (no migration tool)
- Price Finder's Vite config has a custom plugin that auto-spawns the Python backend in dev mode
- Korean text normalization is critical for search accuracy — changes to `text/normalize.py` affect all search results
- AdminPlus sites use jQuery dialogs (`prtView` function) for product details, not page navigation
