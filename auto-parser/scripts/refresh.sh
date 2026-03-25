#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$ROOT_DIR/backend/data" "$ROOT_DIR/data"

if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

if [[ ! -d "$ROOT_DIR/.venv" ]]; then
  echo "Missing .venv. Run ./scripts/dev.sh once to set up dependencies." >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$ROOT_DIR/.venv/bin/activate"

(
  cd "$ROOT_DIR/backend"
  python -m app.migrate
  python -m app.cli_refresh
)

