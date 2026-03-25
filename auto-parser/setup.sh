#!/usr/bin/env bash
# ──────────────────────────────────────────────
# First-time setup — run this ONCE after cloning
# ──────────────────────────────────────────────
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "╔══════════════════════════════════════════╗"
echo "║   B2B Price Finder — First-Time Setup    ║"
echo "╚══════════════════════════════════════════╝"
echo

# 1) Python venv
echo "→ Creating Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r backend/requirements.txt -q
echo "  ✅ Python dependencies installed"

# 2) DB migration
echo "→ Setting up database..."
mkdir -p backend/data
(cd backend && python -m app.migrate)
echo "  ✅ Database ready"

# 3) Node / Frontend
echo "→ Installing frontend dependencies..."
if ! command -v npm &>/dev/null; then
  echo "  ⚠️  npm not found. Install Node.js: brew install node"
  echo "  Then re-run this script."
  exit 1
fi
(cd frontend && npm install --silent)
echo "  ✅ Frontend ready"

echo
echo "═══════════════════════════════════════════"
echo "  Setup complete! To start the app:"
echo "  Double-click  start.command"
echo "  Or run:       bash start.command"
echo "═══════════════════════════════════════════"
