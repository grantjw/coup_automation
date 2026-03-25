#!/bin/bash
# ─────────────────────────────────────────────────────────
# Autonomous Coupang Product Scraper Wrapper
# ─────────────────────────────────────────────────────────
# - Prevents macOS sleep (caffeinate)
# - Auto-restarts on crash/OOM/unhandled exceptions
# - Sleep/wake recovery on IP block (exit code 42)
# - Cleans zombie chromedriver processes between runs
# - Logs session metrics to SCRAPING_LOG.md
# - Exits cleanly when all products are done
#
# Usage:
#   ./run_scraper.sh              # Default: coupang_second_pass
#   ./run_scraper.sh full         # Full pipeline
# ─────────────────────────────────────────────────────────

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

MODE="${1:-coupang_second_pass}"
WRAPPER_LOG="logs/wrapper.log"
SCRAPING_LOG="SCRAPING_LOG.md"

# ── Python environment ────────────────────────────────────
PYTHON="/opt/anaconda3/bin/python3"
if [ ! -f "$PYTHON" ]; then
    PYTHON="$(which python3)"
fi

mkdir -p logs checkpoints data

# ── Prevent sleep ─────────────────────────────────────────
caffeinate -dims &
CAFFEINATE_PID=$!
trap "kill $CAFFEINATE_PID 2>/dev/null; exit" EXIT INT TERM

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Wrapper started (mode=$MODE, PID=$$)" | tee -a "$WRAPPER_LOG"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] caffeinate running (PID=$CAFFEINATE_PID)" >> "$WRAPPER_LOG"

# ── Helper: get remaining product count ───────────────────
get_remaining() {
    "$PYTHON" -c "
import sqlite3, json, os
db = os.path.join('data', 'viability.db')
cp = os.path.join('checkpoints', 'progress.json')
if not os.path.exists(db):
    print(0); exit()
conn = sqlite3.connect(db)
total = conn.execute('SELECT COUNT(DISTINCT product_url) FROM coupang_products WHERE product_url IS NOT NULL').fetchone()[0]
conn.close()
visited = 0
if os.path.exists(cp):
    with open(cp) as f:
        data = json.load(f)
    visited = len(data.get('coupang_second_pass', {}).get('visited_urls', []))
print(max(0, total - visited))
" 2>/dev/null || echo "0"
}

# ── Helper: get session stats for log ─────────────────────
get_session_stats() {
    "$PYTHON" -c "
import sqlite3, json, os
db = os.path.join('data', 'viability.db')
cp = os.path.join('checkpoints', 'progress.json')
conn = sqlite3.connect(db)
total = conn.execute('SELECT COUNT(DISTINCT product_url) FROM coupang_products WHERE product_url IS NOT NULL').fetchone()[0]
with_badge = conn.execute('SELECT COUNT(*) FROM coupang_products WHERE has_purchase_badge = 1').fetchone()[0]
errors = conn.execute('SELECT COUNT(*) FROM coupang_products WHERE has_purchase_badge = -1').fetchone()[0]
conn.close()
visited = 0
if os.path.exists(cp):
    with open(cp) as f:
        data = json.load(f)
    visited = len(data.get('coupang_second_pass', {}).get('visited_urls', []))
print(f'{visited}/{total} visited, {with_badge} with badge, {errors} errors')
" 2>/dev/null || echo "stats unavailable"
}

# ── Helper: count blocks in latest log ────────────────────
count_blocks() {
    local latest_log
    latest_log=$(ls -t logs/coupang_product_*.log 2>/dev/null | head -1)
    if [ -n "$latest_log" ]; then
        local sleep_wakes session_recoveries
        sleep_wakes=$(grep -c "Sleep/wake recovery" "$latest_log" 2>/dev/null || echo 0)
        session_recoveries=$(grep -c "Session-level recovery succeeded" "$latest_log" 2>/dev/null || echo 0)
        echo "${sleep_wakes} sleep/wake cycles, ${session_recoveries} session recoveries"
    else
        echo "no log found"
    fi
}

# ── Sleep/wake recovery ──────────────────────────────────
do_sleep_wake() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Sleep/wake recovery: putting Mac to sleep for 90s..." | tee -a "$WRAPPER_LOG"

    # Kill caffeinate so Mac can actually sleep
    kill "$CAFFEINATE_PID" 2>/dev/null || true

    # Clean up all Chrome/chromedriver processes
    pkill -f "chromedriver" 2>/dev/null || true
    pkill -f "Google Chrome" 2>/dev/null || true
    sleep 2

    # Schedule wake in 90 seconds
    WAKE_TIME=$(date -v+90S '+%m/%d/%y %H:%M:%S')
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Scheduling wake at: $WAKE_TIME" | tee -a "$WRAPPER_LOG"
    sudo pmset schedule wake "$WAKE_TIME" 2>> "$WRAPPER_LOG" || {
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] WARNING: Could not schedule wake. Falling back to 60s sleep." | tee -a "$WRAPPER_LOG"
    }

    # Sleep the Mac (no sudo needed)
    pmset sleepnow

    # --- Script is SUSPENDED here while Mac sleeps ---
    # --- Resumes when Mac wakes up ---

    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Mac woke up! Waiting for network..." | tee -a "$WRAPPER_LOG"
    sleep 15  # Wait for WiFi to reconnect and get new DHCP lease

    # Restart caffeinate to prevent sleep during scraping
    caffeinate -dims &
    CAFFEINATE_PID=$!
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] caffeinate restarted (PID=$CAFFEINATE_PID)" >> "$WRAPPER_LOG"
}

# ── Main loop ─────────────────────────────────────────────
RESTART_COUNT=0
MAX_RESTARTS=50  # Safety limit

while [ "$RESTART_COUNT" -lt "$MAX_RESTARTS" ]; do
    REMAINING=$(get_remaining)

    if [ "$REMAINING" = "0" ]; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] All products done! Exiting." | tee -a "$WRAPPER_LOG"
        break
    fi

    RESTART_COUNT=$((RESTART_COUNT + 1))
    SESSION_START=$(date '+%Y-%m-%d %H:%M:%S')

    echo "" | tee -a "$WRAPPER_LOG"
    echo "[${SESSION_START}] === Session #${RESTART_COUNT} starting ===" | tee -a "$WRAPPER_LOG"
    echo "[${SESSION_START}] ${REMAINING} products remaining" | tee -a "$WRAPPER_LOG"

    # Clean zombie chromedrivers
    pkill -f "undetected_chromedriver" 2>/dev/null || true
    pkill -f "chromedriver" 2>/dev/null || true
    sleep 3

    # Run the scraper
    SCRAPER_EXIT=0
    "$PYTHON" -m src.main --mode "$MODE" 2>&1 | tee -a "$WRAPPER_LOG" || SCRAPER_EXIT=$?

    SESSION_END=$(date '+%Y-%m-%d %H:%M:%S')
    STATS=$(get_session_stats)
    BLOCKS=$(count_blocks)
    NEW_REMAINING=$(get_remaining)

    # Log session to SCRAPING_LOG.md
    cat >> "$SCRAPING_LOG" <<LOGEOF

## Session ${SESSION_START}
- **Mode**: ${MODE}
- **Duration**: ${SESSION_START} → ${SESSION_END}
- **Exit code**: ${SCRAPER_EXIT}
- **Progress**: ${STATS}
- **Blocks**: ${BLOCKS}
- **Remaining after**: ${NEW_REMAINING} products
- **Restart #**: ${RESTART_COUNT}
LOGEOF

    echo "[${SESSION_END}] Session #${RESTART_COUNT} ended (exit=$SCRAPER_EXIT, remaining=$NEW_REMAINING)" | tee -a "$WRAPPER_LOG"

    if [ "$NEW_REMAINING" = "0" ]; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] All products done! Exiting." | tee -a "$WRAPPER_LOG"
        break
    fi

    # Handle exit code 42: IP block → sleep/wake recovery
    if [ "$SCRAPER_EXIT" = "42" ]; then
        do_sleep_wake
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Restarting scraper after sleep/wake..." | tee -a "$WRAPPER_LOG"
        continue
    fi

    # Normal restart (crash, error, etc.) — wait 60s
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Restarting in 60s..." | tee -a "$WRAPPER_LOG"
    sleep 60
done

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Wrapper finished after ${RESTART_COUNT} sessions." | tee -a "$WRAPPER_LOG"

# Remove LaunchAgent if done (no more restarts needed)
PLIST="$HOME/Library/LaunchAgents/com.coupang.scraper.plist"
if [ -f "$PLIST" ]; then
    launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] LaunchAgent removed." | tee -a "$WRAPPER_LOG"
fi
