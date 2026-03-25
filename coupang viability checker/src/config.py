"""Central configuration for the Coupang viability checker."""

import os

# --- Base Paths ---
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
CHECKPOINT_DIR = os.path.join(BASE_DIR, "checkpoints")
LOG_DIR = os.path.join(BASE_DIR, "logs")

# --- Output Files ---
NAVER_KEYWORDS_CSV = os.path.join(DATA_DIR, "naver_keywords.csv")
COUPANG_SEARCH_CSV = os.path.join(DATA_DIR, "coupang_search_results.csv")
COUPANG_PRODUCT_CSV = os.path.join(DATA_DIR, "coupang_product_details.csv")
COUPANG_COMBINED_CSV = os.path.join(DATA_DIR, "coupang_combined.csv")
SQLITE_DB = os.path.join(DATA_DIR, "viability.db")
CHECKPOINT_FILE = os.path.join(CHECKPOINT_DIR, "progress.json")

# --- URLs ---
NAVER_DATALAB_URL = "https://datalab.naver.com/shoppingInsight/sCategory.naver"
COUPANG_BASE_URL = "https://www.coupang.com"
COUPANG_SEARCH_URL = "https://www.coupang.com/np/search?component=&q={keyword}&channel=user"

# --- Naver DataLab Selectors ---
# These use text-based selectors as primary strategy since exact CSS classes are unknown.
# Will be refined after first run using selector discovery.
NAVER_CATEGORY_BUTTON_TEXT = "분야"
NAVER_CATEGORY_LEVEL1_TEXT = "농산물"
NAVER_CATEGORY_LEVEL2_TEXT = "과일"
NAVER_KEYWORD_CONTAINER = "ul.rank_top1000_list"
NAVER_KEYWORD_ITEM = "li"
NAVER_KEYWORD_TEXT = "span.item_title"
NAVER_MORE_BUTTON_TEXT = "더보기"

# --- Coupang Search Page Selectors (CSS Modules - use partial match) ---
# Verified from live page dump 2026-02-21
COUPANG_PRODUCT_ITEM = 'li[class*="ProductUnit_productUnit"]'
COUPANG_PRODUCT_NAME = 'div[class*="ProductUnit_productNameV2"]'
COUPANG_PRODUCT_RATING_AREA = 'div[class*="ProductRating_productRating"]'
COUPANG_PRODUCT_RATING_STARS = 'div[aria-label]'  # aria-label holds rating number
COUPANG_AD_BADGE = 'div[class*="AdMark_adMark"]'
COUPANG_PRODUCT_LIST_CONTAINER = 'div[class*="ProductList_productList"]'

# --- Coupang Product Detail Page ---
# Note: Coupang uses "한 달간" (with space) in some places, "한달간" in others
COUPANG_PURCHASE_COUNT_PATTERN = r"한\s*달간\s*([\d,]+)\s*(?:명\s*이상\s*)?구매"

# --- Delay Configuration (seconds) ---
MIN_DELAY = 2.0
MAX_DELAY = 5.0
BETWEEN_KEYWORD_DELAY = (15.0, 25.0)   # Slower to avoid blocks (~2 keywords/min)
BETWEEN_PRODUCT_DELAY = (8.0, 15.0)    # Slow enough to look human
BETWEEN_BATCH_DELAY = (30.0, 60.0)    # 30-60 sec between batches (per-product delay handles rate limiting)
RETRY_DELAYS = [10.0, 30.0, 60.0]
CAPTCHA_PAUSE = (60.0, 120.0)
KEYWORDS_BEFORE_BREAK = 30             # Pause after every N keywords
KEYWORD_BREAK_DURATION = (90.0, 120.0) # How long to pause
BLOCK_COOLDOWN = 900                   # 15 min fallback cooldown (WiFi reset path)
PAGE_LOAD_TIMEOUT = 30000  # milliseconds

# --- Scraping Parameters ---
TOP_N_KEYWORDS_NAVER = 500
TOP_N_KEYWORDS_COUPANG = 300
TEST_KEYWORD_COUNT = 10
PRODUCT_BATCH_SIZE = 15                # Shorter sessions to reduce fingerprinting risk
MAX_RETRIES = 3
NUM_SEARCH_WORKERS = 1   # Search is heavily protected — 1 browser to avoid blocks
NUM_PRODUCT_WORKERS = 2  # 2 workers with coordinated block recovery
MIN_INTER_REQUEST_GAP = 10.0  # Min seconds between ANY product page load across all workers

# --- Browser Config ---
VIEWPORT = {"width": 1920, "height": 1080}
LOCALE = "ko-KR"
TIMEZONE = "Asia/Seoul"
