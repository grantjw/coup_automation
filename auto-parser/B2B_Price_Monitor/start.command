#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────
# B2B Price Monitor — Double-click this file to start
# ──────────────────────────────────────────────────────────
# Installs a persistent LaunchAgent so price checking
# survives reboots, then opens the dashboard in your browser.
# ──────────────────────────────────────────────────────────

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$DIR/backend"
FRONTEND="$DIR/frontend"
DATA_DIR="$DIR/data"
PYTHON="$BACKEND/.venv/bin/python"
PLIST_NAME="com.b2b.pricemonitor"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
PORT=8099

mkdir -p "$DATA_DIR"

# Load .env if present
if [[ -f "$DIR/.env" ]]; then
  set -a; source "$DIR/.env"; set +a
elif [[ -f "$DIR/../.env" ]]; then
  set -a; source "$DIR/../.env"; set +a
fi

# ── First-time setup ──

if [[ ! -d "$BACKEND/.venv" ]]; then
  echo "First run — creating Python virtual environment..."
  python3 -m venv "$BACKEND/.venv"
fi
source "$BACKEND/.venv/bin/activate"

echo "Checking Python dependencies..."
pip install -q -r "$BACKEND/requirements.txt"

# Install Playwright Chromium if needed
if ! "$PYTHON" -c "import playwright; from playwright.sync_api import sync_playwright" 2>/dev/null; then
  echo "Installing Playwright Chromium..."
  "$PYTHON" -m playwright install chromium
fi

# Ensure frontend is built
if [[ ! -f "$FRONTEND/dist/index.html" ]]; then
  echo "Building frontend..."
  (cd "$FRONTEND" && npm install --silent && npm run build)
fi

# Run DB migration
(cd "$BACKEND" && PYTHONPATH="$BACKEND" "$PYTHON" -m app.migrate 2>/dev/null || true)

# ── Install/update LaunchAgent ──

# Collect env vars to inject into plist
ENV_VARS=""
ENV_VARS="<key>PYTHONPATH</key><string>${BACKEND}</string>"

# Forward MONITOR_ prefixed vars from .env
for var in MONITOR_CHECK_INTERVAL_SECONDS MONITOR_COMPARE_INTERVAL_SECONDS MONITOR_SERVER_PORT MONITOR_LOG_LEVEL MONITOR_PLAYWRIGHT_HEADLESS; do
  if [[ -n "${!var:-}" ]]; then
    ENV_VARS="${ENV_VARS}<key>${var}</key><string>${!var}</string>"
  fi
done

mkdir -p "$HOME/Library/LaunchAgents"

# Unload existing if present
if launchctl list 2>/dev/null | grep -q "$PLIST_NAME"; then
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
fi

cat > "$PLIST_PATH" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>

    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON}</string>
        <string>-m</string>
        <string>uvicorn</string>
        <string>app.main:app</string>
        <string>--port</string>
        <string>${PORT}</string>
        <string>--host</string>
        <string>127.0.0.1</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${BACKEND}</string>

    <key>EnvironmentVariables</key>
    <dict>
        ${ENV_VARS}
    </dict>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <true/>

    <key>StandardOutPath</key>
    <string>${DATA_DIR}/monitor-stdout.log</string>

    <key>StandardErrorPath</key>
    <string>${DATA_DIR}/monitor-stderr.log</string>

    <key>ThrottleInterval</key>
    <integer>30</integer>
</dict>
</plist>
PLIST

launchctl load "$PLIST_PATH"

echo
echo "╔══════════════════════════════════════════╗"
echo "║     B2B Price Monitor is running!        ║"
echo "║                                          ║"
echo "║  Dashboard:  http://localhost:${PORT}        ║"
echo "║                                          ║"
echo "║  Monitor checks every 3h, Compare 6h.    ║"
echo "║  Service persists across reboots.        ║"
echo "║                                          ║"
echo "║  Stop:  launchctl unload \\              ║"
echo "║    ~/Library/LaunchAgents/               ║"
echo "║    com.b2b.pricemonitor.plist            ║"
echo "╚══════════════════════════════════════════╝"
echo

# Wait for server to be ready
for i in $(seq 1 20); do
  if curl -s "http://localhost:${PORT}/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Open dashboard in browser
open "http://localhost:${PORT}"

echo "Dashboard opened. You can close this terminal — the service runs in the background."
echo "Logs: $DATA_DIR/monitor-stdout.log"
