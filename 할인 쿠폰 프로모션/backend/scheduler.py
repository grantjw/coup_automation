import asyncio
import logging
import subprocess
import platform
from datetime import datetime, timedelta

from backend.db import (
    get_active_schedules, get_latest_schedule_coupon,
    add_schedule_coupon, update_schedule_status, get_schedule,
)
from backend.coupang_api import (
    create_downloadable_coupon, publish_coupon_items,
    poll_publish_status,
)
from backend.config import COUPANG_USER_ID

logger = logging.getLogger("scheduler")

POLL_INTERVAL = 30  # seconds

def _notify(title: str, message: str, sound: str = "default"):
    """Send a macOS desktop notification."""
    try:
        if platform.system() == "Darwin":
            script = f'display notification "{message}" with title "{title}"'
            if sound:
                script += f' sound name "{sound}"'
            subprocess.Popen(
                ["osascript", "-e", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        pass  # notifications are best-effort


# SSE log queues for scheduler events
_scheduler_log_queues: dict[int, asyncio.Queue] = {}


def get_scheduler_log_queue(schedule_id: int) -> asyncio.Queue:
    if schedule_id not in _scheduler_log_queues:
        _scheduler_log_queues[schedule_id] = asyncio.Queue()
    return _scheduler_log_queues[schedule_id]


def cleanup_scheduler_log_queue(schedule_id: int):
    _scheduler_log_queues.pop(schedule_id, None)


async def _slog(schedule_id: int, message: str):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] [Schedule #{schedule_id}] {message}"
    logger.info(line)
    q = get_scheduler_log_queue(schedule_id)
    try:
        q.put_nowait(line)
    except asyncio.QueueFull:
        pass


def _compute_next_period(schedule: dict, latest_coupon: dict | None) -> tuple[datetime, datetime] | None:
    """Determine the next coupon period for a schedule.

    Rules:
    - If no coupon exists yet, start from max(schedule.start_date, now)
    - If latest coupon exists, start from max(latest_coupon.period_end, now)
    - Period end = next midnight (or schedule end_date, whichever is sooner)
    - If period_start >= schedule.end_date, schedule is complete
    """
    now = datetime.now()
    schedule_end = datetime.strptime(schedule["end_date"], "%Y-%m-%d %H:%M:%S")

    # Add 3-minute buffer so the start time is in the future when Coupang processes it
    now_buffered = now + timedelta(minutes=3)

    if latest_coupon and latest_coupon["status"] == "success":
        last_end = datetime.strptime(latest_coupon["period_end"], "%Y-%m-%d %H:%M:%S")
        # Start from last end or now+buffer, whichever is later (handles gaps from sleep)
        period_start = max(last_end, now_buffered)
    else:
        schedule_start = datetime.strptime(schedule["start_date"], "%Y-%m-%d %H:%M:%S")
        period_start = max(schedule_start, now_buffered)

    # Schedule is complete
    if period_start >= schedule_end:
        return None

    # Calculate period end (next midnight or schedule end)
    is_midnight = (period_start.hour == 0 and period_start.minute == 0
                   and period_start.second == 0)
    if is_midnight:
        next_midnight = period_start + timedelta(days=1)
    else:
        next_midnight = (period_start + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    period_end = min(next_midnight, schedule_end)

    if period_end <= period_start:
        return None

    return (period_start, period_end)


def _should_create_coupon(schedule: dict, latest_coupon: dict | None) -> bool:
    """Check if we should create a new coupon now.

    Create when:
    - No coupon exists yet and we're past the start date
    - Latest coupon's period_end has passed (or is about to in < 2 min)
    - Latest coupon failed (retry, but only if we're past the start date
      and with a cooldown to avoid rapid-fire retries)
    """
    now = datetime.now()
    schedule_start = datetime.strptime(schedule["start_date"], "%Y-%m-%d %H:%M:%S")
    schedule_end = datetime.strptime(schedule["end_date"], "%Y-%m-%d %H:%M:%S")

    if now >= schedule_end:
        return False

    if now < schedule_start:
        return False

    if not latest_coupon:
        return True

    if latest_coupon["status"] == "failed":
        # Retry with cooldown (5 min) to avoid rapid-fire API calls
        if latest_coupon.get("created_at"):
            last_attempt = datetime.fromisoformat(latest_coupon["created_at"])
            if now - last_attempt < timedelta(minutes=5):
                return False
        return True

    if latest_coupon["status"] == "success":
        last_end = datetime.strptime(latest_coupon["period_end"], "%Y-%m-%d %H:%M:%S")
        buffer = timedelta(minutes=2)
        return now >= (last_end - buffer)

    return False


async def _create_scheduled_coupon(schedule: dict, period_start: datetime, period_end: datetime):
    """Create a single coupon for a schedule period."""
    schedule_id = schedule["id"]
    ps_str = period_start.strftime("%Y-%m-%d %H:%M:%S")
    pe_str = period_end.strftime("%Y-%m-%d %H:%M:%S")

    await _slog(schedule_id, f"쿠폰 생성 시작: {ps_str} ~ {pe_str}")

    option_ids = [oid.strip() for oid in schedule["option_ids"].split(",") if oid.strip()]
    vendor_item_ids = [int(oid) for oid in option_ids]

    type_of_discount = "RATE" if schedule["discount_type"] == "정률" else "PRICE"
    policies = [{
        "title": schedule["brand_name"],
        "typeOfDiscount": type_of_discount,
        "description": schedule["title"],
        "minimumPrice": schedule["min_purchase"],
        "discount": schedule["discount_percent"],
        "maximumDiscountPrice": schedule["max_discount"],
        "maximumPerDaily": schedule["max_issue"],
    }]

    contract_id = schedule["contract_id"]
    user_id = COUPANG_USER_ID or "api"

    try:
        # Step 1: Create coupon
        status_code, result = create_downloadable_coupon(
            title=schedule["title"],
            contract_id=contract_id,
            start_date=ps_str,
            end_date=pe_str,
            user_id=user_id,
            policies=policies,
        )
        coupon_id = result.get("couponId")
        await _slog(schedule_id, f"couponId: {coupon_id} (HTTP {status_code})")

        # Step 2: Publish items
        await _slog(schedule_id, f"아이템 발행 중... ({len(vendor_item_ids)}개)")
        _, publish_result = publish_coupon_items(coupon_id, vendor_item_ids, user_id=user_id)

        item_result = publish_result[0] if isinstance(publish_result, list) else publish_result
        req_status = item_result.get("requestResultStatus", "")
        error_code = item_result.get("errorCode")
        error_msg = item_result.get("errorMessage")
        if req_status == "FAIL" or error_code:
            raise Exception(f"아이템 발행 요청 실패: {error_code} - {error_msg}")

        result_body = item_result.get("body", {})
        transaction_id = result_body.get("requestTransactionId", "")

        # Step 3: Poll status
        if transaction_id:
            # Use a dummy run_id for the poll function (it just needs a queue)
            tx_result = await poll_publish_status(
                run_id=schedule_id * -1,  # negative to avoid collision with manual runs
                request_transaction_id=transaction_id,
            )
            succeeded = tx_result.get("succeeded", 0)
            item_total = tx_result.get("total", 0)
            await _slog(schedule_id, f"발행 완료! ({succeeded}/{item_total} 성공)")
        else:
            await _slog(schedule_id, "발행 완료!")

        # Record success
        add_schedule_coupon(
            schedule_id=schedule_id,
            coupon_id=str(coupon_id),
            status="success",
            period_start=ps_str,
            period_end=pe_str,
        )
        await _slog(schedule_id, f"쿠폰 #{coupon_id} 생성 완료")
        _notify(
            f"쿠폰 생성 완료 — {schedule['name']}",
            f"#{coupon_id} ({ps_str[:10]} ~ {pe_str[:10]})",
            "Glass",
        )

        # Check if schedule is now complete
        schedule_end = datetime.strptime(schedule["end_date"], "%Y-%m-%d %H:%M:%S")
        if period_end >= schedule_end:
            update_schedule_status(schedule_id, "completed")
            await _slog(schedule_id, "스케줄 완료!")
            _notify(
                f"스케줄 완료 — {schedule['name']}",
                "모든 쿠폰이 성공적으로 생성되었습니다.",
                "Hero",
            )

    except Exception as e:
        error_str = str(e)
        await _slog(schedule_id, f"오류: {error_str}")
        add_schedule_coupon(
            schedule_id=schedule_id,
            coupon_id=None,
            status="failed",
            period_start=ps_str,
            period_end=pe_str,
            error_message=error_str,
        )
        _notify(
            f"쿠폰 생성 실패 — {schedule['name']}",
            error_str[:80],
            "Basso",
        )
        # If error contains CIR14 (duplicate coupon), mark as error to pause
        if "CIR14" in error_str:
            update_schedule_status(schedule_id, "error")
            await _slog(schedule_id, "CIR14 충돌 - 스케줄 일시정지됨")


async def _tick():
    """One scheduler tick — check all active schedules."""
    schedules = get_active_schedules()

    for schedule in schedules:
        schedule_id = schedule["id"]
        latest = get_latest_schedule_coupon(schedule_id)

        # Check if schedule period has ended
        now = datetime.now()
        schedule_end = datetime.strptime(schedule["end_date"], "%Y-%m-%d %H:%M:%S")
        if now >= schedule_end:
            update_schedule_status(schedule_id, "completed")
            await _slog(schedule_id, "스케줄 기간 종료 - 완료 처리")
            continue

        if not _should_create_coupon(schedule, latest):
            continue

        period = _compute_next_period(schedule, latest)
        if period is None:
            update_schedule_status(schedule_id, "completed")
            await _slog(schedule_id, "스케줄 완료!")
            continue

        period_start, period_end = period

        # Log gap if any
        if latest and latest["status"] == "success":
            last_end = datetime.strptime(latest["period_end"], "%Y-%m-%d %H:%M:%S")
            gap = period_start - last_end
            if gap > timedelta(minutes=5):
                gap_hours = gap.total_seconds() / 3600
                await _slog(schedule_id, f"갭 감지: {gap_hours:.1f}시간 (절전/오프라인)")
                _notify(
                    f"갭 감지 — {schedule['name']}",
                    f"{gap_hours:.1f}시간 공백 발생, 자동 복구 중...",
                    "Purr",
                )
                add_schedule_coupon(
                    schedule_id=schedule_id,
                    coupon_id=None,
                    status="gap",
                    period_start=last_end.strftime("%Y-%m-%d %H:%M:%S"),
                    period_end=period_start.strftime("%Y-%m-%d %H:%M:%S"),
                    error_message=f"갭 {gap_hours:.1f}시간 (절전/오프라인)",
                )

        await _create_scheduled_coupon(schedule, period_start, period_end)


async def run_scheduler():
    """Main scheduler loop — runs forever."""
    logger.info("Scheduler started (interval: %ds)", POLL_INTERVAL)
    while True:
        try:
            await _tick()
        except Exception as e:
            logger.error("Scheduler tick error: %s", e)
        await asyncio.sleep(POLL_INTERVAL)
