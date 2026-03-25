# Scraping Log

Running journal of scraping sessions. Auto-updated by `run_scraper.sh`.
Each session entry records config, duration, results, and blocks encountered.

## History

### Pre-automation sessions (manual runs, 2026-02-21)

- **Total products in DB**: 7,182 (from first pass)
- **Visited via checkpoint**: 1,878 / 7,182
- **Badge distribution**: 868 with badge, 6,288 without (includes unvisited defaults), 26 errors
- **Issues encountered**:
  - W1 crashed at 05:45 from `ERR_INTERNET_DISCONNECTED` (WiFi race condition)
  - 33 WiFi resets in ~15 hours, 6.6 hours spent in cooldowns (44% of runtime)
  - 13/33 blocks needed double WiFi reset (10-min cooldown insufficient)
  - Net speed: 0.4 products/min
- **Fixes applied (2026-02-22)**:
  - Added network error handling (catch `ERR_INTERNET_DISCONNECTED` etc.)
  - Smart recovery: tries fresh driver before WiFi reset (session vs IP block)
  - Removed double-throttling (rate limiter + per-product sleep)
  - Interruptible sleeps (shutdown-aware)
  - WiFi connectivity verification after reset
  - BLOCK_COOLDOWN: 600s → 900s
  - PRODUCT_BATCH_SIZE: 25 → 15
  - Added zombie chromedriver cleanup on startup
  - Driver page_load_timeout = 30s

## Session 2026-02-22 13:36:59
- **Mode**: coupang_second_pass
- **Duration**: 2026-02-22 13:36:59 → 2026-02-22 13:37:06
- **Exit code**: 1
- **Progress**: 1878/7182 visited, 868 with badge, 26 errors
- **Blocks**: 34 WiFi resets, 0
0 session recoveries
- **Remaining after**: 5304 products
- **Restart #**: 1

## Session 2026-02-22 13:38:07
- **Mode**: coupang_second_pass
- **Duration**: 2026-02-22 13:38:07 → 2026-02-22 13:38:11
- **Exit code**: 1
- **Progress**: 1878/7182 visited, 868 with badge, 26 errors
- **Blocks**: 34 WiFi resets, 0
0 session recoveries
- **Remaining after**: 5304 products
- **Restart #**: 2

## Session 2026-02-22 16:24:15
- **Mode**: coupang_second_pass
- **Duration**: 2026-02-22 16:24:15 → 2026-02-22 16:24:37
- **Exit code**: 1
- **Progress**: 2171/7182 visited, 974 with badge, 48 errors
- **Blocks**: 0
0 sleep/wake cycles, 0
0 session recoveries
- **Remaining after**: 5011 products
- **Restart #**: 1
