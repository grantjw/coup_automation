import asyncio
import hmac
import hashlib
import time
import os
import requests
from datetime import datetime, timedelta

from backend.config import (
    COUPANG_ACCESS_KEY,
    COUPANG_SECRET_KEY,
    COUPANG_VENDOR_ID,
    COUPANG_CONTRACT_ID,
    COUPANG_USER_ID,
    COUPANG_API_BASE,
    COUPANG_API_COUPON_CREATE,
    COUPANG_API_COUPON_ITEMS,
    COUPANG_API_REQUEST_STATUS,
    COUPANG_API_VENDOR_COUPONS,
    COUPANG_API_VENDOR_CONTRACT,
)
from backend.db import update_run_status, upsert_option_ids

# --- Log queue (shared with main.py SSE) ---

_log_queues: dict[int, asyncio.Queue] = {}


def get_log_queue(run_id: int) -> asyncio.Queue:
    if run_id not in _log_queues:
        _log_queues[run_id] = asyncio.Queue()
    return _log_queues[run_id]


def cleanup_log_queue(run_id: int):
    _log_queues.pop(run_id, None)


async def _log(run_id: int, message: str):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {message}"
    print(line)
    q = get_log_queue(run_id)
    await q.put(line)


# --- HMAC-SHA256 Authentication ---

def _generate_authorization(method: str, path: str, query: str = "") -> dict:
    # Use datetime.utcnow() to get UTC time without mutating the process timezone
    utc_now = datetime.utcnow()
    datetime_str = utc_now.strftime('%y%m%d') + 'T' + utc_now.strftime('%H%M%S') + 'Z'

    message = datetime_str + method + path + query
    signature = hmac.new(
        COUPANG_SECRET_KEY.encode('utf-8'),
        message.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()

    authorization = (
        f"CEA algorithm=HmacSHA256, access-key={COUPANG_ACCESS_KEY}, "
        f"signed-date={datetime_str}, signature={signature}"
    )

    return {
        "Authorization": authorization,
        "X-Requested-By": COUPANG_ACCESS_KEY,
        "Content-Type": "application/json",
    }


def _request(method: str, path: str, body: dict | None = None, query: str = "") -> tuple[int, dict]:
    """Make an API request. Returns (status_code, response_json)."""
    headers = _generate_authorization(method.upper(), path, query)
    url = COUPANG_API_BASE + path
    if query:
        url += "?" + query

    if method.upper() == "GET":
        resp = requests.get(url, headers=headers, timeout=30)
    elif method.upper() == "POST":
        resp = requests.post(url, headers=headers, json=body, timeout=30)
    elif method.upper() == "PUT":
        resp = requests.put(url, headers=headers, json=body, timeout=30)
    elif method.upper() == "DELETE":
        resp = requests.delete(url, headers=headers, timeout=30)
    else:
        raise ValueError(f"Unsupported method: {method}")

    if not resp.ok:
        try:
            err = resp.json()
            msg = err.get("errorMessage") or err.get("message") or resp.text
        except Exception:
            msg = resp.text
        raise Exception(f"쿠팡 API 오류 ({resp.status_code}): {msg}")

    data = resp.json() if resp.text else {}
    return resp.status_code, data


# --- Coupon API Functions ---

def create_downloadable_coupon(
    title: str,
    contract_id: str,
    start_date: str,
    end_date: str,
    user_id: str,
    policies: list[dict],
) -> tuple[int, dict]:
    body = {
        "title": title,
        "contractId": contract_id,
        "couponType": "DOWNLOAD",
        "startDate": start_date,
        "endDate": end_date,
        "userId": user_id,
        "policies": policies,
    }
    return _request("POST", COUPANG_API_COUPON_CREATE, body=body)


def publish_coupon_items(coupon_id: int, vendor_item_ids: list[int], user_id: str = "") -> tuple[int, dict]:
    body = {
        "couponItems": [
            {
                "couponId": str(coupon_id),
                "userId": user_id or COUPANG_USER_ID,
                "vendorItemIds": vendor_item_ids,
            }
        ]
    }
    return _request("PUT", COUPANG_API_COUPON_ITEMS, body=body)


def check_request_status(request_transaction_id: str) -> tuple[int, dict]:
    query = f"requestTransactionId={request_transaction_id}"
    return _request("GET", COUPANG_API_REQUEST_STATUS, query=query)


async def poll_publish_status(
    run_id: int,
    request_transaction_id: str,
    max_attempts: int = 10,
    interval: float = 3.0,
) -> dict:
    for attempt in range(1, max_attempts + 1):
        await _log(run_id, f"  발행 상태 확인 중... (시도 {attempt}/{max_attempts})")
        _, result = check_request_status(request_transaction_id)
        tx = result.get("transactionStatusResponse", {})
        status = tx.get("status", "")
        if status in ("SUCCESS", "DONE"):
            return tx
        if status == "FAIL":
            failed_items = tx.get("couponFailedVendorItemIdResponses", [])
            reasons = [f"{item.get('vendorItemId')}: {item.get('failureReason')}" for item in failed_items]
            raise Exception(f"아이템 발행 실패: {'; '.join(reasons)}")
        await asyncio.sleep(interval)
    raise Exception(f"아이템 발행 상태 확인 타임아웃 ({max_attempts}회 시도)")


def list_coupons(vendor_id: str | None = None) -> dict:
    vid = vendor_id or COUPANG_VENDOR_ID
    path = COUPANG_API_VENDOR_COUPONS.format(vendorId=vid)
    _, data = _request("GET", path)
    return data


def get_coupon_items(coupon_id: int) -> dict:
    path = f"/v2/providers/marketplace_openapi/apis/api/v1/coupons/{coupon_id}"
    _, data = _request("GET", path)
    return data


def get_contracts(vendor_id: str | None = None) -> dict:
    vid = vendor_id or COUPANG_VENDOR_ID
    path = COUPANG_API_VENDOR_CONTRACT.format(vendorId=vid)
    _, data = _request("GET", path)
    return data


# --- Coupon Period Splitting ---

def split_coupon_periods(start_dt: datetime, end_dt: datetime) -> list[tuple[datetime, datetime]]:
    """
    Split a date range into coupon periods of at most 24h each.

    Rules:
      - First coupon: start → next midnight (00:00:00)
      - Middle coupons: midnight (00:00:00) → next midnight (00:00:00), exactly 24h
      - Last coupon: midnight → end_dt (uses the user-specified end)

    No overlap between consecutive coupons (Coupang rejects overlapping
    coupons on the same option ID with CIR14).

    If the total range is <= 24h, returns a single period as-is.
    """
    max_duration = timedelta(hours=24)

    # If range fits in one coupon, return as-is
    if end_dt - start_dt <= max_duration:
        return [(start_dt, end_dt)]

    periods = []
    current_start = start_dt

    while current_start < end_dt:
        is_midnight = (current_start.hour == 0 and current_start.minute == 0
                       and current_start.second == 0)

        if is_midnight:
            next_midnight = current_start + timedelta(days=1)
        else:
            # Partial first day → next midnight
            next_midnight = (current_start + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )

        current_end = min(next_midnight, end_dt)

        if current_end > current_start:
            periods.append((current_start, current_end))

        current_start = next_midnight

    return periods


# --- Full Coupon Renewal Workflow ---

async def _create_single_coupon(
    run_id: int,
    idx: int,
    total: int,
    title: str,
    contract_id: str,
    start_date: str,
    end_date: str,
    user_id: str,
    policies: list[dict],
    vendor_item_ids: list[int],
) -> int:
    """Create one coupon and publish items. Returns coupon_id."""
    prefix = f"[{idx}/{total}]" if total > 1 else ""

    await _log(run_id, f"{prefix} 쿠폰 생성 중... ({start_date} ~ {end_date})")

    # Step 1: Create coupon (STANDBY)
    status_code, result = create_downloadable_coupon(
        title=title,
        contract_id=contract_id,
        start_date=start_date,
        end_date=end_date,
        user_id=user_id,
        policies=policies,
    )

    coupon_id = result.get("couponId")
    await _log(run_id, f"{prefix} couponId: {coupon_id} (HTTP {status_code})")

    # Step 2: Publish items (STANDBY → APPLIED)
    await _log(run_id, f"{prefix} 아이템 발행 중... ({len(vendor_item_ids)}개)")
    _, publish_result = publish_coupon_items(coupon_id, vendor_item_ids, user_id=user_id)

    # Response is an array
    item_result = publish_result[0] if isinstance(publish_result, list) else publish_result
    req_status = item_result.get("requestResultStatus", "")
    error_code = item_result.get("errorCode")
    error_msg = item_result.get("errorMessage")
    if req_status == "FAIL" or error_code:
        raise Exception(f"아이템 발행 요청 실패: {error_code} - {error_msg}")

    result_body = item_result.get("body", {})
    transaction_id = result_body.get("requestTransactionId", "")

    # Step 3: Poll status if async
    if transaction_id:
        tx_result = await poll_publish_status(run_id, transaction_id)
        succeeded = tx_result.get("succeeded", 0)
        item_total = tx_result.get("total", 0)
        await _log(run_id, f"{prefix} 발행 완료! ({succeeded}/{item_total} 성공)")
    else:
        await _log(run_id, f"{prefix} 발행 완료!")

    return coupon_id


async def run_full_coupon_renewal(
    run_id: int,
    title: str,
    contract_id: str,
    start_date: str,
    end_date: str,
    user_id: str,
    brand_name: str,
    discount_type: str,
    discount_percent: int,
    min_purchase: int,
    max_discount: int,
    max_issue: int,
    option_ids: list[str],
):
    try:
        start_dt = datetime.strptime(start_date, "%Y-%m-%d %H:%M:%S")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S")

        periods = split_coupon_periods(start_dt, end_dt)
        total_coupons = len(periods)

        await _log(run_id, f"제목: {title}")
        await _log(run_id, f"계약ID: {contract_id}")
        await _log(run_id, f"전체 기간: {start_date} ~ {end_date}")
        await _log(run_id, f"옵션ID: {len(option_ids)}개")
        await _log(run_id, f"생성할 쿠폰: {total_coupons}개")
        if total_coupons > 1:
            for i, (ps, pe) in enumerate(periods, 1):
                await _log(run_id, f"  쿠폰 {i}: {ps.strftime('%m/%d %H:%M')} ~ {pe.strftime('%m/%d %H:%M')}")

        type_of_discount = "RATE" if discount_type == "정률" else "PRICE"
        policies = [{
            "title": brand_name,
            "typeOfDiscount": type_of_discount,
            "description": title,
            "minimumPrice": min_purchase,
            "discount": discount_percent,
            "maximumDiscountPrice": max_discount,
            "maximumPerDaily": max_issue,
        }]

        vendor_item_ids = [int(oid) for oid in option_ids]
        created_coupon_ids = []

        for i, (period_start, period_end) in enumerate(periods, 1):
            ps_str = period_start.strftime("%Y-%m-%d %H:%M:%S")
            pe_str = period_end.strftime("%Y-%m-%d %H:%M:%S")

            coupon_id = await _create_single_coupon(
                run_id=run_id,
                idx=i,
                total=total_coupons,
                title=title,
                contract_id=contract_id,
                start_date=ps_str,
                end_date=pe_str,
                user_id=user_id,
                policies=policies,
                vendor_item_ids=vendor_item_ids,
            )
            created_coupon_ids.append(coupon_id)

        await _log(run_id, f"모든 쿠폰 생성 완료! ({len(created_coupon_ids)}/{total_coupons}개 성공)")
        update_run_status(
            run_id, "success",
            coupon_id=",".join(str(c) for c in created_coupon_ids),
        )
        upsert_option_ids(option_ids)

    except Exception as e:
        await _log(run_id, f"오류 발생: {e}")
        update_run_status(run_id, "failed", error_message=str(e))

    await _log(run_id, "END")
