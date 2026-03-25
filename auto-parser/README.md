## B2B Price Finder (MVP)

Search Korean product names across multiple vendor price lists hosted in Google Sheets (in inconsistent formats). The app ingests vendor sheets into a local DB, then provides fast fuzzy search + source links + parsing debug tooling.

## Tech stack

- **Backend**: Python FastAPI
- **DB**: SQLite (dev, persistent)
- **Frontend**: React (Vite) + Tailwind

## Quickstart (1 command)

### Prereqs

- Python **3.11+**
- Node **18+**

### Run

```bash
bash ./scripts/dev.sh
```

This starts:
- Backend on `http://localhost:8000`
- Frontend on `http://localhost:5173`

## Configuration

Vendors are defined in `backend/vendors.yaml`.

Each vendor supports `access_mode`:
- **public_csv**: tries Google Sheets CSV export endpoints
- **public_gviz**: uses Google Visualization API JSON
- **pubhtml**: parses published-to-web HTML
- **api_private**: Google Sheets API via service account (setup below)

## Refresh / Sync

- UI button: **Refresh data**
- API: `POST /api/refresh`
- CLI:

```bash
./scripts/refresh.sh
```

### Scheduled refresh (cron)

Example (runs hourly):

```bash
0 * * * * cd /path/to/auto-parser && ./scripts/refresh.sh >> ./data/refresh.log 2>&1
```

## Private Sheets (Google Sheets API / Service Account)

1) Create a Google Cloud project + enable **Google Sheets API**.
2) Create a **Service Account**, download JSON key.
3) Share the private sheet with the service account email as **Viewer**.
4) Set env var:

```bash
export GOOGLE_SERVICE_ACCOUNT_JSON=/absolute/path/to/service-account.json
```

For local dev, put it in `.env` at repo root:

```bash
GOOGLE_SERVICE_ACCOUNT_JSON=/absolute/path/to/service-account.json
```

## Parsing Debug

- UI: click **Debug** for a vendor
- API:
  - `GET /api/debug/{vendor_id}?gid=...`

It returns:
- detected header row + score
- chosen column mapping
- sample extracted rows
- reasons (keyword hits, fallbacks)

## How to add a vendor

Edit `backend/vendors.yaml` and add:
- `vendor_id`, `vendor_name`
- `source_url`
- `access_mode`
- `gids` (recommended for public CSV/GVIZ)
- optional `hints` (known column names, preferred keywords)

## Env example

See `config/example.env` for a template.

