from pydantic import BaseModel


class CouponFormData(BaseModel):
    coupon_type: str = "다운로드쿠폰"
    brand_name: str = "10번째 완판"
    event_name: str = "행사기념 할인 쿠폰"
    contract_id: str = ""
    validity_mode: str = "날짜지정"
    valid_from: str | None = None
    valid_to: str | None = None
    duration_hours: int = 24
    discount_type: str = "정률"
    min_purchase: int = 5000
    discount_percent: int = 30
    max_discount: int = 3000
    max_issue_per_person: int = 100
    product_add_mode: str = "옵션ID"
    option_ids: list[str] = []


class RunResponse(BaseModel):
    run_id: int
    status: str
    message: str
    valid_from: str | None = None
    valid_to: str | None = None


class TimingInfo(BaseModel):
    valid_from: str
    valid_to: str
    last_coupon_end: str | None = None
    has_gap: bool = False
    gap_message: str | None = None


class ScheduleCreate(BaseModel):
    name: str
    start_date: str
    end_date: str
    title: str = "행사기념 할인 쿠폰"
    brand_name: str = "10번째 완판"
    discount_type: str = "정률"
    discount_percent: int = 30
    min_purchase: int = 5000
    max_discount: int = 3000
    max_issue: int = 100
    option_ids: list[str] = []
    contract_id: str = ""


class ScheduleUpdate(BaseModel):
    name: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    title: str | None = None
    brand_name: str | None = None
    discount_type: str | None = None
    discount_percent: int | None = None
    min_purchase: int | None = None
    max_discount: int | None = None
    max_issue: int | None = None
    option_ids: list[str] | None = None
    contract_id: str | None = None
