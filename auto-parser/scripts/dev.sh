#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$ROOT_DIR/backend/data" "$ROOT_DIR/data"

# Load env if present (do NOT require it)
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

if [[ ! -d "$ROOT_DIR/.venv" ]]; then
  python3 -m venv "$ROOT_DIR/.venv"
fi

# shellcheck disable=SC1091
source "$ROOT_DIR/.venv/bin/activate"

python -m pip install --upgrade pip
pip install -r "$ROOT_DIR/backend/requirements.txt"

(
  cd "$ROOT_DIR/backend"
  python -m app.migrate
)

(
  cd "$ROOT_DIR/backend"
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
) &

BACK_PID=$!
trap 'kill $BACK_PID || true' EXIT

cd "$ROOT_DIR/frontend"
if [[ ! -d node_modules ]]; then
  npm install
fi
npm run dev -- --host 0.0.0.0 --port 5173

