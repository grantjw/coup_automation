#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$DIR/backend"
PLIST_NAME="com.b2b.pricemonitor"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
LOG_DIR="$DIR/data"
PYTHON="$BACKEND/.venv/bin/python"

mkdir -p "$LOG_DIR"
mkdir -p "$HOME/Library/LaunchAgents"

# Ensure venv exists
if [ ! -f "$PYTHON" ]; then
  echo "Error: Python venv not found. Run scripts/dev.sh first to set up."
  exit 1
fi

# Unload existing if present
if launchctl list | grep -q "$PLIST_NAME"; then
  echo "Unloading existing service..."
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
fi

cat > "$PLIST_PATH" << EOF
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
        <string>8099</string>
        <string>--host</string>
        <string>127.0.0.1</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${BACKEND}</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONPATH</key>
        <string>${BACKEND}</string>
    </dict>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <true/>

    <key>StandardOutPath</key>
    <string>${LOG_DIR}/monitor-stdout.log</string>

    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/monitor-stderr.log</string>

    <key>ThrottleInterval</key>
    <integer>30</integer>
</dict>
</plist>
EOF

echo "Loading LaunchAgent..."
launchctl load "$PLIST_PATH"

echo ""
echo "Service installed and started!"
echo "  Plist: $PLIST_PATH"
echo "  Server: http://localhost:8099"
echo "  Logs: $LOG_DIR/monitor-stdout.log"
echo ""
echo "Commands:"
echo "  Stop:    launchctl unload $PLIST_PATH"
echo "  Start:   launchctl load $PLIST_PATH"
echo "  Status:  launchctl list | grep $PLIST_NAME"
