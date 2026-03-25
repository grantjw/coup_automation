from datetime import datetime, timedelta
from backend.db import get_last_coupon_end_time
from backend.config import DEFAULT_COUPON_DURATION_HOURS, COUPON_START_BUFFER_MINUTES


def calculate_coupon_times(
    override_from: str | None = None,
    override_to: str | None = None,
    duration_hours: int = DEFAULT_COUPON_DURATION_HOURS,
) -> dict:
    """
    Calculate valid_from and valid_to for the next coupon.

    Returns dict with:
      - valid_from: ISO datetime string
      - valid_to: ISO datetime string
      - last_coupon_end: ISO datetime string or None
      - has_gap: bool
      - gap_message: str or None

    Timing strategy:
      1. If user provides both overrides, use them directly.
      2. If last coupon's valid_to is >2 min in the future, chain from it (no gap).
      3. If last coupon's valid_to is <=2 min away or in the past, start from now + buffer.
      4. If no previous coupon, start from now + buffer.
    """
    now = datetime.now()
    buffer = timedelta(minutes=COUPON_START_BUFFER_MINUTES)

    # Get last coupon end time from DB
    last_end = get_last_coupon_end_time()
    last_end_str = last_end.isoformat() if last_end else None

    # User overrides both times
    if override_from and override_to:
        vf = datetime.fromisoformat(override_from).replace(tzinfo=None)
        vt = datetime.fromisoformat(override_to).replace(tzinfo=None)
        has_gap = False
        gap_msg = None
        if last_end and vf > last_end:
            gap = vf - last_end
            if gap.total_seconds() > 0:
                has_gap = True
                mins = int(gap.total_seconds() / 60)
                gap_msg = f"경고: 이전 쿠폰 만료와 {mins}분 갭이 발생합니다."
        return {
            "valid_from": vf.isoformat(),
            "valid_to": vt.isoformat(),
            "last_coupon_end": last_end_str,
            "has_gap": has_gap,
            "gap_message": gap_msg,
        }

    has_gap = False
    gap_msg = None

    if last_end and last_end > now + buffer:
        # Chain from previous coupon's end (no gap)
        valid_from = last_end
    elif last_end and last_end > now:
        # Less than 2 min left — too close, use buffer
        valid_from = now + buffer
        gap_seconds = (valid_from - last_end).total_seconds()
        if gap_seconds > 0:
            has_gap = True
            gap_msg = f"경고: 이전 쿠폰 만료까지 2분 미만이라 약 {int(gap_seconds/60)}분 갭이 발생할 수 있습니다."
    elif last_end and last_end <= now:
        # Already expired — gap already exists
        valid_from = now + buffer
        gap = now - last_end
        mins = int(gap.total_seconds() / 60)
        has_gap = True
        gap_msg = f"경고: 이전 쿠폰이 {mins}분 전 만료되었습니다. 가격 갭이 발생했을 수 있습니다."
    else:
        # No previous coupon
        valid_from = now + buffer

    # Round to nearest minute
    valid_from = valid_from.replace(second=0, microsecond=0)
    if valid_from <= now:
        valid_from += timedelta(minutes=1)

    valid_to = valid_from + timedelta(hours=duration_hours)

    return {
        "valid_from": valid_from.isoformat(),
        "valid_to": valid_to.isoformat(),
        "last_coupon_end": last_end_str,
        "has_gap": has_gap,
        "gap_message": gap_msg,
    }
