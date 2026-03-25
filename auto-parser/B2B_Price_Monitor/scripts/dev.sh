#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$DIR/backend"
FRONTEND="$DIR/frontend"
DATA_DIR="$DIR/data"

mkdir -p "$DATA_DIR"

# --- Python venv ---
if [ ! -d "$BACKEND/.venv" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv "$BACKEND/.venv"
fi
source "$BACKEND/.venv/bin/activate"

echo "Installing Python dependencies..."
pip install -q -r "$BACKEND/requirements.txt"

# Install Playwright browsers if needed
if ! python -c "from playwright.sync_api import sync_playwright; sync_playwright().start().chromium" 2>/dev/null; then
  echo "Installing Playwright Chromium..."
  python -m playwright install chromium
fi

# --- Node ---
if [ ! -d "$FRONTEND/node_modules" ]; then
  echo "Installing Node dependencies..."
  cd "$FRONTEND" && npm install
fi

# --- Run DB migration ---
cd "$BACKEND"
PYTHONPATH="$BACKEND" python -m app.migrate

# --- Start backend & frontend ---
echo "Starting backend on :8099 ..."
PYTHONPATH="$BACKEND" uvicorn app.main:app --port 8099 --reload &
BACKEND_PID=$!

echo "Starting frontend on :5174 ..."
cd "$FRONTEND" && npm run dev &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit" INT TERM

echo ""
echo "========================================="
echo "  B2B Price Monitor"
echo "  Backend:  http://localhost:8099"
echo "  Frontend: http://localhost:5174"
echo "========================================="
echo ""

wait
