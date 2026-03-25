#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────
# B2B Price Finder — Double-click this file to start the app
# ──────────────────────────────────────────────────────────
# On macOS, .command files open in Terminal when double-clicked.
# The app auto-refreshes vendor data on startup and every 2 hours.
# ──────────────────────────────────────────────────────────

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

# Load .env if present
if [[ -f ".env" ]]; then
  set -a; source .env; set +a
fi

# Auto-setup if first run
if [[ ! -d ".venv" ]]; then
  echo "First run detected — running setup..."
  bash setup.sh
fi

source .venv/bin/activate
mkdir -p backend/data

# Ensure DB exists
(cd backend && python -m app.migrate 2>/dev/null || true)

# Ensure frontend deps exist
if [[ ! -d "frontend/node_modules" ]]; then
  echo "Installing frontend dependencies..."
  (cd frontend && npm install --silent)
fi

echo
echo "╔══════════════════════════════════════════╗"
echo "║      B2B Price Finder is starting...     ║"
echo "║                                          ║"
echo "║  Dashboard:  http://localhost:5180        ║"
echo "║  API:        http://localhost:8001        ║"
echo "║                                          ║"
echo "║  Data refreshes automatically on startup ║"
echo "║  and every 2 hours.                      ║"
echo "║                                          ║"
echo "║  Press Ctrl+C to stop.                   ║"
echo "╚══════════════════════════════════════════╝"
echo

# Start frontend (Vite's backendPlugin auto-starts the backend)
(
  cd frontend
  npm run dev -- --host 127.0.0.1 --port 5180
) &
FRONT_PID=$!

# Open browser automatically
sleep 5
open "http://localhost:5180" 2>/dev/null || true

# Wait for exit
cleanup() {
  echo
  echo "Shutting down..."
  kill $FRONT_PID 2>/dev/null || true
  wait 2>/dev/null || true
  echo "Stopped."
}
trap cleanup EXIT INT TERM

wait $FRONT_PID
