#!/usr/bin/env bash
set -euo pipefail

PLIST_NAME="com.b2b.pricemonitor"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"

if [ -f "$PLIST_PATH" ]; then
  echo "Unloading service..."
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
  rm "$PLIST_PATH"
  echo "Service uninstalled."
else
  echo "Service not installed."
fi
