import asyncio
import csv
import io
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from backend.config import (
    FRONTEND_DIR, DATA_DIR, BASE_DIR,
    COUPANG_ACCESS_KEY, COUPANG_CONTRACT_ID, COUPANG_VENDOR_ID, COUPANG_USER_ID,
)
from backend.db import (
    init_db, log_run, get_recent_runs, get_option_id_history,
    import_option_ids_from_csv,
    create_schedule, get_all_schedules, get_schedule,
    update_schedule_status, update_schedule, delete_schedule,
    get_schedule_coupons, get_latest_schedule_coupon,
)
from backend.models import CouponFormData, RunResponse, TimingInfo, ScheduleCreate, ScheduleUpdate
from backend.timing import calculate_coupon_times
from backend.coupang_api import (
    run_full_coupon_renewal, get_log_queue, cleanup_log_queue,
    list_coupons, get_contracts, get_coupon_items, split_coupon_periods,
)
from backend import config
from backend.scheduler import run_scheduler, _compute_next_period, get_scheduler_log_queue, cleanup_scheduler_log_queue

ENV_PATH = BASE_DIR / ".env"

ENV_KEYS = [
    "COUPANG_ACCESS_KEY",
    "COUPANG_SECRET_KEY",
    "COUPANG_VENDOR_ID",
    "COUPANG_CONTRACT_ID",
    "COUPANG_USER_ID",
]


def _read_env() -> dict:
    """Read .env file and return key-value dict."""
    result = {k: "" for k in ENV_KEYS}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                if key in result:
                    result[key] = value.strip()
    return result


def _write_env(values: dict):
    """Write key-value dict to .env file."""
    lines = []
    for key in ENV_KEYS:
        val = values.get(key, "")
        lines.append(f"{key}={val}")
    ENV_PATH.write_text("\n".join(lines) + "\n")


class EnvUpdate(BaseModel):
    COUPANG_ACCESS_KEY: str = ""
    COUPANG_SECRET_KEY: str = ""
    COUPANG_VENDOR_ID: str = ""
    COUPANG_CONTRACT_ID: str = ""
    COUPANG_USER_ID: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    # Start scheduler background task
    scheduler_task = asyncio.create_task(run_scheduler())
    yield
    scheduler_task.cancel()


app = FastAPI(title="쿠폰 자동 갱신", lifespan=lifespan)


# --- API Routes ---

@app.get("/api/defaults")
def get_defaults():
    # Auto-fetch contract ID if not set
    contract_id = config.COUPANG_CONTRACT_ID
    if not contract_id and config.COUPANG_ACCESS_KEY:
        try:
            result = get_contracts()
            content = result.get("data", {}).get("content", [])
            if content:
                contract_id = str(content[0]["contractId"])
                config.COUPANG_CONTRACT_ID = contract_id
        except Exception:
            pass

    return {
        "coupon_type": config.DEFAULT_COUPON_TYPE,
        "brand_name": config.DEFAULT_BRAND_NAME,
        "event_name": config.DEFAULT_EVENT_NAME,
        "validity_mode": config.DEFAULT_VALIDITY_MODE,
        "duration_hours": config.DEFAULT_COUPON_DURATION_HOURS,
        "discount_type": config.DEFAULT_DISCOUNT_TYPE,
        "min_purchase": config.DEFAULT_MIN_PURCHASE,
        "discount_percent": config.DEFAULT_DISCOUNT_PERCENT,
        "max_discount": config.DEFAULT_MAX_DISCOUNT,
        "max_issue_per_person": config.DEFAULT_MAX_ISSUE_PER_PERSON,
        "product_add_mode": config.DEFAULT_PRODUCT_ADD_MODE,
        "contract_id": contract_id,
        "api_configured": bool(config.COUPANG_ACCESS_KEY),
        "vendor_id": config.COUPANG_VENDOR_ID,
    }


@app.get("/api/next-times")
def get_next_times():
    result = calculate_coupon_times()
    return TimingInfo(**result)


@app.get("/api/history")
def get_history():
    return get_recent_runs(30)


@app.get("/api/option-ids")
def get_option_ids():
    return get_option_id_history()


@app.post("/api/run-coupon")
async def api_run_coupon(form: CouponFormData, bg: BackgroundTasks):
    if not form.option_ids:
        return JSONResponse(
            status_code=400,
            content={"detail": "옵션ID를 하나 이상 입력해주세요."},
        )

    if not COUPANG_ACCESS_KEY:
        return JSONResponse(
            status_code=400,
            content={"detail": "API Key가 설정되지 않았습니다. .env 파일을 확인해주세요."},
        )

    contract_id = form.contract_id or COUPANG_CONTRACT_ID
    if not contract_id:
        return JSONResponse(
            status_code=400,
            content={"detail": "Contract ID가 설정되지 않았습니다."},
        )

    # Calculate times
    timing = calculate_coupon_times(
        override_from=form.valid_from,
        override_to=form.valid_to,
        duration_hours=form.duration_hours,
    )

    # Format dates for Coupang API (yyyy-MM-dd HH:mm:ss) — strip timezone, ensure seconds
    from datetime import datetime as _dt
    def _fmt_coupang_date(iso_str):
        # Parse any ISO format, convert to naive local time string
        dt = _dt.fromisoformat(iso_str)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    vf = _fmt_coupang_date(timing["valid_from"])
    vt = _fmt_coupang_date(timing["valid_to"])

    # Log the run
    run_id = log_run(
        coupon_type=form.coupon_type,
        brand_name=form.brand_name,
        event_name=form.event_name,
        valid_from=timing["valid_from"],
        valid_to=timing["valid_to"],
        discount_type=form.discount_type,
        discount_percent=form.discount_percent,
        min_purchase=form.min_purchase,
        max_discount=form.max_discount,
        max_issue=form.max_issue_per_person,
        option_ids=",".join(form.option_ids),
    )

    # Start API workflow in background
    bg.add_task(
        run_full_coupon_renewal,
        run_id=run_id,
        title=form.event_name,
        contract_id=contract_id,
        start_date=vf,
        end_date=vt,
        user_id=COUPANG_USER_ID or "api",
        brand_name=form.brand_name,
        discount_type=form.discount_type,
        discount_percent=form.discount_percent,
        min_purchase=form.min_purchase,
        max_discount=form.max_discount,
        max_issue=form.max_issue_per_person,
        option_ids=form.option_ids,
    )

    return RunResponse(
        run_id=run_id,
        status="running",
        message="쿠폰 생성 API 호출이 시작되었습니다.",
        valid_from=timing["valid_from"],
        valid_to=timing["valid_to"],
    )


@app.get("/api/stream/{run_id}")
async def stream_logs(run_id: int):
    async def event_generator():
        q = get_log_queue(run_id)
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=60.0)
                if msg.endswith("END"):
                    yield {"event": "done", "data": "완료"}
                    cleanup_log_queue(run_id)
                    break
                yield {"event": "log", "data": msg}
            except asyncio.TimeoutError:
                yield {"event": "ping", "data": "keepalive"}

    return EventSourceResponse(event_generator())


@app.get("/api/coupons")
def api_list_coupons():
    try:
        result = list_coupons()
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"detail": f"쿠폰 목록 조회 실패: {e}"},
        )


@app.get("/api/preview-split")
def api_preview_split(valid_from: str, valid_to: str):
    """Preview how the date range will be split into coupon periods."""
    from datetime import datetime as _dt
    try:
        start = _dt.fromisoformat(valid_from)
        end = _dt.fromisoformat(valid_to)
        periods = split_coupon_periods(start, end)
        return {
            "total": len(periods),
            "periods": [
                {
                    "start": ps.strftime("%Y-%m-%d %H:%M:%S"),
                    "end": pe.strftime("%Y-%m-%d %H:%M:%S"),
                }
                for ps, pe in periods
            ],
        }
    except Exception as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})


@app.get("/api/coupons/{coupon_id}/items")
def api_get_coupon_items(coupon_id: int):
    try:
        result = get_coupon_items(coupon_id)
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"detail": f"쿠폰 아이템 조회 실패: {e}"},
        )


@app.get("/api/contracts")
def api_get_contracts():
    try:
        result = get_contracts()
        return result
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"detail": f"계약 조회 실패: {e}"},
        )


@app.post("/api/import-csv")
async def api_import_csv(file: UploadFile = File(...)):
    content = await file.read()
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    import_option_ids_from_csv(rows)
    return {"message": f"{len(rows)}개 옵션ID를 가져왔습니다.", "count": len(rows)}


# --- Schedule Routes ---

@app.get("/api/schedules")
def api_list_schedules():
    schedules = get_all_schedules()
    # Enrich with latest coupon info and computed next period
    for s in schedules:
        latest = get_latest_schedule_coupon(s["id"])
        s["latest_coupon"] = latest
        coupons = get_schedule_coupons(s["id"])
        s["total_coupons"] = len([c for c in coupons if c["status"] == "success"])
        s["total_failed"] = len([c for c in coupons if c["status"] == "failed"])
        s["total_gaps"] = len([c for c in coupons if c["status"] == "gap"])

        # Compute next period
        if s["status"] == "active":
            period = _compute_next_period(s, latest)
            if period:
                s["next_period_start"] = period[0].strftime("%Y-%m-%d %H:%M:%S")
                s["next_period_end"] = period[1].strftime("%Y-%m-%d %H:%M:%S")
                # Time until next creation
                now = datetime.now()
                if latest and latest["status"] == "success":
                    last_end = datetime.strptime(latest["period_end"], "%Y-%m-%d %H:%M:%S")
                    delta = last_end - now
                    if delta.total_seconds() > 0:
                        s["next_in_seconds"] = delta.total_seconds()
                    else:
                        s["next_in_seconds"] = 0
                else:
                    s["next_in_seconds"] = 0
    return schedules


@app.post("/api/schedules")
def api_create_schedule(form: ScheduleCreate):
    if not form.option_ids:
        return JSONResponse(status_code=400, content={"detail": "옵션ID를 하나 이상 입력해주세요."})
    contract_id = form.contract_id or config.COUPANG_CONTRACT_ID
    if not contract_id:
        return JSONResponse(status_code=400, content={"detail": "Contract ID가 필요합니다."})

    schedule_id = create_schedule(
        name=form.name,
        start_date=form.start_date,
        end_date=form.end_date,
        title=form.title,
        brand_name=form.brand_name,
        discount_type=form.discount_type,
        discount_percent=form.discount_percent,
        min_purchase=form.min_purchase,
        max_discount=form.max_discount,
        max_issue=form.max_issue,
        option_ids=",".join(form.option_ids),
        contract_id=contract_id,
    )
    return {"id": schedule_id, "message": "스케줄이 생성되었습니다."}


@app.get("/api/schedules/{schedule_id}")
def api_get_schedule(schedule_id: int):
    s = get_schedule(schedule_id)
    if not s:
        return JSONResponse(status_code=404, content={"detail": "스케줄을 찾을 수 없습니다."})
    s["coupons"] = get_schedule_coupons(schedule_id)
    return s


@app.put("/api/schedules/{schedule_id}")
def api_update_schedule(schedule_id: int, form: ScheduleUpdate):
    s = get_schedule(schedule_id)
    if not s:
        return JSONResponse(status_code=404, content={"detail": "스케줄을 찾을 수 없습니다."})
    updates = {}
    for field, value in form.model_dump(exclude_none=True).items():
        if field == "option_ids":
            updates["option_ids"] = ",".join(value)
        else:
            updates[field] = value
    if updates:
        update_schedule(schedule_id, **updates)
    return {"message": "스케줄이 수정되었습니다."}


@app.post("/api/schedules/{schedule_id}/pause")
def api_pause_schedule(schedule_id: int):
    s = get_schedule(schedule_id)
    if not s:
        return JSONResponse(status_code=404, content={"detail": "스케줄을 찾을 수 없습니다."})
    update_schedule_status(schedule_id, "paused")
    return {"message": "스케줄이 일시정지되었습니다."}


@app.post("/api/schedules/{schedule_id}/resume")
def api_resume_schedule(schedule_id: int):
    s = get_schedule(schedule_id)
    if not s:
        return JSONResponse(status_code=404, content={"detail": "스케줄을 찾을 수 없습니다."})
    update_schedule_status(schedule_id, "active")
    return {"message": "스케줄이 재개되었습니다."}


@app.delete("/api/schedules/{schedule_id}")
def api_delete_schedule(schedule_id: int):
    s = get_schedule(schedule_id)
    if not s:
        return JSONResponse(status_code=404, content={"detail": "스케줄을 찾을 수 없습니다."})
    if s["status"] == "active":
        return JSONResponse(status_code=400, content={"detail": "활성 스케줄은 먼저 일시정지한 후 삭제할 수 있습니다."})
    delete_schedule(schedule_id)
    return {"message": "스케줄이 삭제되었습니다."}


@app.get("/api/schedules/{schedule_id}/coupons")
def api_get_schedule_coupons(schedule_id: int):
    return get_schedule_coupons(schedule_id)


@app.get("/api/schedules/{schedule_id}/stream")
async def api_schedule_stream(schedule_id: int):
    async def event_generator():
        q = get_scheduler_log_queue(schedule_id)
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=30.0)
                yield {"event": "log", "data": msg}
            except asyncio.TimeoutError:
                yield {"event": "ping", "data": "keepalive"}

    return EventSourceResponse(event_generator())


# --- Settings (.env) Routes ---

@app.get("/api/settings")
def api_get_settings():
    env = _read_env()
    # Mask secrets for display (show first 8 chars + ***)
    masked = {}
    for k, v in env.items():
        if "SECRET" in k and v:
            masked[k] = v[:8] + "***" if len(v) > 8 else "***"
        else:
            masked[k] = v
    return {"values": env, "masked": masked}


@app.post("/api/settings")
def api_save_settings(update: EnvUpdate):
    current = _read_env()
    new_vals = update.model_dump()
    # If secret field is masked (ends with ***), keep the old value
    for key in ENV_KEYS:
        if new_vals.get(key, "").endswith("***"):
            new_vals[key] = current.get(key, "")
    _write_env(new_vals)
    # Update os.environ + config module so changes take effect without restart
    for key in ENV_KEYS:
        os.environ[key] = new_vals[key]
    config.COUPANG_ACCESS_KEY = new_vals["COUPANG_ACCESS_KEY"]
    config.COUPANG_SECRET_KEY = new_vals["COUPANG_SECRET_KEY"]
    config.COUPANG_VENDOR_ID = new_vals["COUPANG_VENDOR_ID"]
    config.COUPANG_CONTRACT_ID = new_vals["COUPANG_CONTRACT_ID"]
    config.COUPANG_USER_ID = new_vals["COUPANG_USER_ID"]
    return {"success": True, "message": "설정이 저장되었습니다. 서버가 자동으로 다시 로드됩니다."}


# --- Static Files (must be last) ---
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
