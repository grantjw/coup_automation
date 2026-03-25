import os
from pathlib import Path
from dotenv import load_dotenv

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SQLITE_DB = DATA_DIR / "coupon.db"
FRONTEND_DIR = BASE_DIR / "frontend"

# Load .env
load_dotenv(BASE_DIR / ".env")

# Coupang Open API credentials
COUPANG_ACCESS_KEY = os.getenv("COUPANG_ACCESS_KEY", "")
COUPANG_SECRET_KEY = os.getenv("COUPANG_SECRET_KEY", "")
COUPANG_VENDOR_ID = os.getenv("COUPANG_VENDOR_ID", "")
COUPANG_CONTRACT_ID = os.getenv("COUPANG_CONTRACT_ID", "")
COUPANG_USER_ID = os.getenv("COUPANG_USER_ID", "")

# Coupang Open API URLs
COUPANG_API_BASE = "https://api-gateway.coupang.com"
COUPANG_API_COUPON_CREATE = "/v2/providers/marketplace_openapi/apis/api/v1/coupons"
COUPANG_API_COUPON_ITEMS = "/v2/providers/marketplace_openapi/apis/api/v1/coupon-items"
COUPANG_API_REQUEST_STATUS = "/v2/providers/marketplace_openapi/apis/api/v1/coupons/transactionStatus"
COUPANG_API_VENDOR_COUPONS = "/v2/providers/fms/apis/api/v2/vendors/{vendorId}/coupons"
COUPANG_API_VENDOR_CONTRACT = "/v2/providers/fms/apis/api/v2/vendors/{vendorId}/contract/list"

# Default coupon form values
DEFAULT_COUPON_TYPE = "다운로드쿠폰"
DEFAULT_BRAND_NAME = "10번째 완판"
DEFAULT_EVENT_NAME = "행사기념 할인 쿠폰"
DEFAULT_VALIDITY_MODE = "날짜지정"
DEFAULT_COUPON_DURATION_HOURS = 24
DEFAULT_DISCOUNT_TYPE = "정률"
DEFAULT_MIN_PURCHASE = 5000
DEFAULT_DISCOUNT_PERCENT = 30
DEFAULT_MAX_DISCOUNT = 3000
DEFAULT_MAX_ISSUE_PER_PERSON = 100
DEFAULT_PRODUCT_ADD_MODE = "옵션ID"

# Timing
COUPON_START_BUFFER_MINUTES = 2
