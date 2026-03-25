"""Enhanced live monitor for the Coupang product scraper.

Reads 4 data sources (all on-disk, no scraper code changes needed):
  1. ps aux         → process alive/dead, chromedriver count
  2. checkpoint JSON → visited URL count
  3. SQLite DB       → badge stats
  4. log files       → per-worker status, recent activity, errors
"""

import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "logs")
CHECKPOINT_FILE = os.path.join(BASE_DIR, "checkpoints", "progress.json")
SQLITE_DB = os.path.join(DATA_DIR, "viability.db")
SEARCH_CSV = os.path.join(DATA_DIR, "coupang_search_results.csv")

REFRESH_INTERVAL = 5  # seconds

# --- ANSI codes ---
CLEAR = "\033[2J\033[H"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
DIM = "\033[2m"
RESET = "\033[0m"
BOLD = "\033[1m"
BLINK = "\033[5m"


# ─────────────────────────────────────────────────────────
# Data collection
# ─────────────────────────────────────────────────────────

def check_process():
    """Check if the scraper process and Chrome browsers are alive."""
    try:
        out = subprocess.check_output(["ps", "aux"], text=True)
    except Exception:
        return {"alive": False, "pid": None, "browsers": 0}

    pid = None
    for line in out.splitlines():
        if "src.main" in line and "--mode" in line and "grep" not in line:
            parts = line.split()
            pid = int(parts[1])
            break

    browsers = sum(
        1 for line in out.splitlines()
        if "undetected_chromedriver" in line and "grep" not in line
    )

    return {"alive": pid is not None, "pid": pid, "browsers": browsers}


def get_checkpoint_progress():
    """Read visited URL count and file modification time from checkpoint."""
    if not os.path.exists(CHECKPOINT_FILE):
        return {"visited": 0, "mtime": None}
    try:
        mtime = os.path.getmtime(CHECKPOINT_FILE)
        with open(CHECKPOINT_FILE, "r") as f:
            cp = json.load(f)
        visited = len(cp.get("coupang_second_pass", {}).get("visited_urls", []))
        return {"visited": visited, "mtime": mtime}
    except Exception:
        return {"visited": 0, "mtime": None}


def get_total_urls():
    """Get total product URL count from SQLite (faster than reading CSV)."""
    if not os.path.exists(SQLITE_DB):
        return 0
    try:
        conn = sqlite3.connect(SQLITE_DB)
        cur = conn.execute("SELECT COUNT(*) FROM coupang_products")
        total = cur.fetchone()[0]
        conn.close()
        return total
    except Exception:
        return 0


def get_badge_stats():
    """Query SQLite for detailed badge statistics."""
    stats = {
        "with_badge": 0, "without_badge": 0, "errors": 0,
        "avg_count": 0, "max_count": 0, "min_count": 0,
    }
    if not os.path.exists(SQLITE_DB):
        return stats
    try:
        conn = sqlite3.connect(SQLITE_DB)
        cur = conn.execute("""
            SELECT
                SUM(CASE WHEN has_purchase_badge = 1 THEN 1 ELSE 0 END),
                SUM(CASE WHEN has_purchase_badge = -1 THEN 1 ELSE 0 END),
                COALESCE(AVG(CASE WHEN has_purchase_badge = 1 THEN purchase_count END), 0),
                COALESCE(MAX(CASE WHEN has_purchase_badge = 1 THEN purchase_count END), 0),
                COALESCE(MIN(CASE WHEN has_purchase_badge = 1 THEN purchase_count END), 0)
            FROM coupang_products
        """)
        row = cur.fetchone()
        conn.close()
        if row:
            stats["with_badge"] = row[0] or 0
            stats["errors"] = row[1] or 0
            stats["avg_count"] = int(row[2])
            stats["max_count"] = row[3] or 0
            stats["min_count"] = row[4] or 0
            # without_badge is derived in render from visited - with - errors
    except Exception:
        pass
    return stats


def get_latest_log_file():
    """Find the most recent coupang_product log file."""
    pattern = os.path.join(LOG_DIR, "coupang_product_*.log")
    files = sorted(glob.glob(pattern), key=os.path.getmtime, reverse=True)
    return files[0] if files else None


def parse_log_tail(log_path, num_lines=200):
    """Parse the last N lines of the log file for worker status and recent activity."""
    if not log_path or not os.path.exists(log_path):
        return {"workers": {}, "recent": [], "alerts": []}

    try:
        with open(log_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return {"workers": {}, "recent": [], "alerts": []}

    tail = lines[-num_lines:] if len(lines) > num_lines else lines

    workers = {}  # worker_label -> {last_line, batch, item, timestamp}
    alerts = []
    recent_display = []

    # Patterns
    batch_re = re.compile(r"\[(W\d+)\] Batch (\d+)/(\d+) \((\d+) URLs\)")
    item_re = re.compile(r"\[(W\d+)\]\s+\[(\d+)/(\d+)\]")
    ts_re = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
    blocked_re = re.compile(r"[Bb]locked|Access Denied|coordinated recovery|WiFi reset|cooldown", re.IGNORECASE)
    error_re = re.compile(r"\[ERROR\]|\[WARNING\]")

    for line in tail:
        line_stripped = line.strip()
        if not line_stripped:
            continue

        # Extract timestamp
        ts_match = ts_re.match(line_stripped)
        ts_str = ts_match.group(1) if ts_match else None

        # Track worker batch progress
        batch_match = batch_re.search(line_stripped)
        if batch_match:
            wk = batch_match.group(1)
            workers.setdefault(wk, {})
            workers[wk]["batch"] = f"{batch_match.group(2)}/{batch_match.group(3)}"
            workers[wk]["batch_size"] = batch_match.group(4)
            workers[wk]["last_ts"] = ts_str
            workers[wk]["last_action"] = f"Starting batch {batch_match.group(2)}/{batch_match.group(3)}"

        # Track worker item progress
        item_match = item_re.search(line_stripped)
        if item_match:
            wk = item_match.group(1)
            workers.setdefault(wk, {})
            workers[wk]["item"] = f"{item_match.group(2)}/{item_match.group(3)}"
            workers[wk]["last_ts"] = ts_str
            workers[wk]["last_action"] = f"Product {item_match.group(2)}/{item_match.group(3)}"

        # Detect block recovery / WiFi reset
        if blocked_re.search(line_stripped):
            alerts.append(line_stripped)

        # Detect errors/warnings
        if error_re.search(line_stripped):
            alerts.append(line_stripped)

    # Build recent display lines (last 10 meaningful lines)
    for line in lines[-30:]:
        line_stripped = line.strip()
        if line_stripped and "[DEBUG]" not in line_stripped:
            recent_display.append(line_stripped)
    recent_display = recent_display[-10:]

    # Check log file freshness
    log_mtime = os.path.getmtime(log_path)
    log_age = time.time() - log_mtime

    return {
        "workers": workers,
        "recent": recent_display,
        "alerts": alerts[-5:],  # last 5 alerts
        "log_age": log_age,
        "log_file": os.path.basename(log_path),
    }


# ─────────────────────────────────────────────────────────
# Display
# ─────────────────────────────────────────────────────────

def bar(current, total, width=40):
    if total == 0:
        return "[" + " " * width + "]"
    filled = int(width * current / total)
    return f"[{'█' * filled}{'░' * (width - filled)}]"


def format_duration(seconds):
    if seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        return f"{int(seconds // 60)}m {int(seconds % 60)}s"
    else:
        return f"{int(seconds // 3600)}h {int((seconds % 3600) // 60)}m"


def colorize_log_line(line):
    """Add color to a log line based on level."""
    if "[ERROR]" in line:
        return f"{RED}{line}{RESET}"
    elif "[WARNING]" in line:
        return f"{YELLOW}{line}{RESET}"
    elif "Blocked" in line or "blocked" in line or "recovery" in line.lower():
        return f"{RED}{line}{RESET}"
    elif "cooldown" in line.lower() or "WiFi" in line:
        return f"{YELLOW}{line}{RESET}"
    elif "[W1]" in line or "[W2]" in line:
        return f"{DIM}{line}{RESET}"
    return f"{DIM}{line}{RESET}"


def render(proc, total, checkpoint, badge, log_info, rate_str, eta_str, idle_sec):
    """Render the full dashboard."""
    visited = checkpoint["visited"]
    pct = (visited / total * 100) if total > 0 else 0
    remaining = total - visited
    now_str = datetime.now().strftime("%H:%M:%S")

    print(CLEAR, end="")
    width = 60

    # ── Header ──
    print(f"{BOLD}{'═' * width}{RESET}")
    print(f"{BOLD}  COUPANG PRODUCT SCRAPER MONITOR       {DIM}{now_str}{RESET}")
    print(f"{BOLD}{'═' * width}{RESET}")
    print()

    # ── Section 1: Process Status ──
    if proc["alive"]:
        status = f"{GREEN}{BOLD}● RUNNING{RESET}"
        pid_str = f"  PID {proc['pid']}"
    else:
        status = f"{RED}{BOLD}{BLINK}● STOPPED{RESET}"
        pid_str = f"  {RED}Process not found!{RESET}"

    browser_color = GREEN if proc["browsers"] >= 2 else (YELLOW if proc["browsers"] == 1 else RED)
    browser_str = f"{browser_color}{proc['browsers']} browser(s){RESET}"

    print(f"  Status:    {status}{pid_str}")
    print(f"  Browsers:  {browser_str}")

    # Check log freshness for additional status
    log_age = log_info.get("log_age", 999)
    if proc["alive"] and log_age > 660:
        print(f"  Activity:  {YELLOW}No log activity for {format_duration(log_age)}{RESET}")
    elif proc["alive"] and log_age > 120:
        print(f"  Activity:  {YELLOW}Last log {format_duration(log_age)} ago (batch pause / rate limit){RESET}")
    elif proc["alive"]:
        print(f"  Activity:  {GREEN}Active{RESET} (last log {int(log_age)}s ago)")

    print()

    # ── Section 2: Progress ──
    print(f"  {CYAN}Progress{RESET}")
    print(f"    {visited:,} / {total:,}  ({pct:.1f}%)")
    print(f"    {bar(visited, total)}")
    print(f"    Speed: {BOLD}{rate_str}{RESET}   ETA: {BOLD}{eta_str}{RESET}   Left: {remaining:,}")
    print()

    # ── Section 3: Badge Stats ──
    without_badge = max(0, visited - badge["with_badge"] - badge["errors"])
    scraped = visited
    badge_pct = (badge["with_badge"] / scraped * 100) if scraped > 0 else 0
    print(f"  {CYAN}Badge Results{RESET}  ({scraped:,} scraped)")
    print(f"    {GREEN}✓{RESET} With badge:     {GREEN}{badge['with_badge']:,}{RESET}  ({badge_pct:.1f}%)")
    print(f"      Without badge:  {without_badge:,}")
    print(f"    {RED}✗{RESET} Errors:         {RED}{badge['errors']}{RESET}")
    if badge["with_badge"] > 0:
        print(f"    Avg purchases:    {badge['avg_count']:,}   "
              f"Range: {badge['min_count']:,} – {badge['max_count']:,}")
    print()

    # ── Section 4: Per-Worker Status ──
    workers = log_info.get("workers", {})
    if workers:
        print(f"  {CYAN}Workers{RESET}")
        for wk in sorted(workers.keys()):
            w = workers[wk]
            last_ts = w.get("last_ts", "?")
            batch = w.get("batch", "?")
            item = w.get("item", "?")
            action = w.get("last_action", "?")

            # Check if worker seems idle
            worker_idle = ""
            if last_ts and last_ts != "?":
                try:
                    wk_time = datetime.strptime(last_ts, "%Y-%m-%d %H:%M:%S")
                    wk_age = (datetime.now() - wk_time).total_seconds()
                    if wk_age > 660:
                        worker_idle = f"  {RED}(idle {format_duration(wk_age)}){RESET}"
                    elif wk_age > 120:
                        worker_idle = f"  {YELLOW}(idle {format_duration(wk_age)}){RESET}"
                except Exception:
                    pass

            print(f"    [{BOLD}{wk}{RESET}]  Batch {batch}  Item {item}  "
                  f"{DIM}{last_ts}{RESET}{worker_idle}")
        print()

    # ── Section 5: Alerts ──
    alerts = log_info.get("alerts", [])
    if alerts:
        print(f"  {RED}{BOLD}⚠ Alerts{RESET}")
        for a in alerts[-3:]:
            # Truncate long lines
            display = a[:100] + "..." if len(a) > 100 else a
            print(f"    {RED}{display}{RESET}")
        print()

    if not proc["alive"]:
        print(f"  {RED}{BOLD}{'─' * width}{RESET}")
        print(f"  {RED}{BOLD}  ⚠  SCRAPER IS NOT RUNNING!{RESET}")
        print(f"  {RED}{BOLD}  Restart: python -m src.main --mode coupang_second_pass{RESET}")
        print(f"  {RED}{BOLD}{'─' * width}{RESET}")
        print()
    elif idle_sec > 700:
        print(f"  {YELLOW}{BOLD}  ⚠  No progress for {format_duration(idle_sec)} "
              f"— may be blocked or stalled{RESET}")
        print()

    # ── Section 6: Recent Log ──
    recent = log_info.get("recent", [])
    if recent:
        log_file = log_info.get("log_file", "")
        print(f"  {CYAN}Recent Activity{RESET}  {DIM}({log_file}){RESET}")
        for line in recent[-8:]:
            # Trim timestamp prefix for compactness (keep HH:MM:SS)
            display = line
            ts_match = re.match(r"\d{4}-\d{2}-\d{2} (\d{2}:\d{2}:\d{2}),\d+ (.+)", line)
            if ts_match:
                display = f"{DIM}{ts_match.group(1)}{RESET} {ts_match.group(2)}"
            display = colorize_log_line(display) if not ts_match else display
            # Truncate
            if len(display) > 100:
                display = display[:97] + "..."
            print(f"    {display}")
        print()

    print(f"  {DIM}Refreshing every {REFRESH_INTERVAL}s. Ctrl+C to stop.{RESET}")


# ─────────────────────────────────────────────────────────
# Main loop
# ─────────────────────────────────────────────────────────

def main():
    prev_visited = None
    last_change = time.time()
    rate_samples = []

    # Cache total (doesn't change during a run)
    total = get_total_urls()

    while True:
        try:
            proc = check_process()
            checkpoint = get_checkpoint_progress()
            badge = get_badge_stats()
            log_path = get_latest_log_file()
            log_info = parse_log_tail(log_path)

            visited = checkpoint["visited"]
            now = time.time()

            # Refresh total occasionally (in case first pass added rows)
            if int(now) % 60 == 0:
                total = get_total_urls()

            # Track rate from visited count changes
            if prev_visited is not None and visited > prev_visited:
                delta = visited - prev_visited
                elapsed = now - last_change
                if elapsed > 0:
                    rate_samples.append((delta, elapsed))
                last_change = now
                rate_samples = rate_samples[-20:]

            if prev_visited is not None and visited == prev_visited:
                idle_sec = now - last_change
            else:
                idle_sec = 0

            prev_visited = visited

            # Calculate rate
            if rate_samples:
                total_items = sum(s[0] for s in rate_samples)
                total_time = sum(s[1] for s in rate_samples)
                rate = total_items / total_time * 60 if total_time > 0 else 0
                remaining = total - visited
                eta_sec = remaining / (rate / 60) if rate > 0 else 0
                rate_str = f"{rate:.1f}/min"
                eta_str = format_duration(eta_sec)
            else:
                rate_str = "calculating..."
                eta_str = "calculating..."

            render(proc, total, checkpoint, badge, log_info, rate_str, eta_str, idle_sec)

            time.sleep(REFRESH_INTERVAL)

        except KeyboardInterrupt:
            print(f"\n{BOLD}Monitor stopped.{RESET}")
            sys.exit(0)
        except Exception as e:
            print(f"{RED}Monitor error: {e}{RESET}")
            time.sleep(REFRESH_INTERVAL)


if __name__ == "__main__":
    main()
