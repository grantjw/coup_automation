I basically need to automate the process (you need to create an app) where in coupang wing I am selling a products and I just want to enter the option ids and the default options (all the options should be changable if I want to and displayble in the UI)

I also want the option IDs that were previously used in this automation as part of the UI so that I can just reuse it later. 

The gist is that I want to renew this coupon every 24 hours because setting a 24hour coupon does the countdown and I want to automate it such that with a click of a button I can renew the coupon. 
It's cumbersome for me to go inside the website to renew the coupon everytime.

I need an app/UI so that I can press run and it will automatically renew the coupon. 
I wrote the instructions on how I would renew the coupon and the defaults you need to set. 
Also make sure that the default "valid_from_datetime" and "valid_to_datetime" is set up in such a way that when I run it the coupons don't have gaps. The gaps in the coupon will increase the price and will cause the price to shoot up which is the absolute worst. 
feel free to use a database, maybe even a csv file that can be used as a log to pull up previous option ids and which products are being sold. 

Also I can either give you a csv file of the products and option ids for each coupon or you can scrape them from "https://wing.coupang.com/vendor-inventory/list?searchKeywordType=ALL&searchKeywords=&salesMethod=ALL&productStatus=ALL&stockSearchType=ALL&shippingFeeSearchType=ALL&displayCategoryCodes=&listingStartTime=null&listingEndTime=null&saleEndDateSearchType=ALL&bundledShippingSearchType=ALL&upBundling=ALL&displayDeletedProduct=false&shippingMethod=ALL&exposureStatus=ALL&locale=ko_KR&sortMethod=SORT_BY_ITEM_LEVEL_UNIT_SOLD&countPerPage=50&page=1"

1. https://wing.coupang.com/front/seller-promotion-platform/sfc/coupon/new/coupon-apply
ID: grantjkw
PS: Gr95an02? 

2. press "할인쿠폰 만들기"
3. 
# ===== 할인쿠폰 만들기 =====

coupon_form = {
    # --- STEP 1. 쿠폰 정보 입력 ---
    "쿠폰종류": coupon_type,  # "즉시할인쿠폰" | "다운로드쿠폰"  (스크린샷: 다운로드쿠폰) 

    # 할인쿠폰명 (3개 입력/구성 요소처럼 보임)
    "할인쿠폰명": {
        "브랜드명(선택)": brand_name_optional,  # default: "10번째 완판" (없으면 "" or None)
        "행사명(필수)": event_name_required,     # default: "행사기념 할인 쿠폰"
    },



    # 쿠폰 유효기간
    "쿠폰_유효기간": {
        "방식": validity_mode,  # "날짜지정" | "발행일로부터"
        # 날짜 지정일 때
        "시작일시": valid_from_datetime,  # default: current time + 2 minutes 
        "종료일시": valid_to_datetime,     # default: valid_from_datetime + 4 minutes

    },

    # 할인방식
    "할인방식": {
        "종류": discount_type,  # "정률" | "정액"  (스크린샷: 정률)

        # 정률(%)일 때: 구간/조건을 여러 개 추가 가능(+추가)
        "정률_조건목록": [
            {
                "이상구매금액(원)": min_purchase_amount_1,  # default: 5000
                "할인율(%)": discount_percent_1,            # default: 30
                "최대할인금액(원)": max_discount_amount_1   # default: 3000
            },
            # 필요하면 추가
            # {"이상구매금액(원)": ..., "할인율(%)": ..., "최대할인금액(원)": ...},
        ],


    # 발급 제한
    "최대_발급_개수(1인/1일)": max_issue_per_person_per_day,  # default: 100

    # --- STEP 2. 쿠폰 적용 상품 추가 ---
    "상품_추가_방식": product_add_mode,  # "옵션ID" | "엑셀파일업로드" (스크린샷: 옵션ID)

    # 옵션ID 방식일 때 (여러 개 입력, Enter 또는 콤마로 구분)
    "옵션ID_입력": {
        "옵션ID_리스트": option_id_list, #make the option id as input with comma separated
    },

    # UI 버튼/액션(자동화 흐름에서 호출할 트리거)
    "액션": {
        "상품조회_버튼": action_click_search_products,  --> just click 

    after that I need to press "할인쿠폰 만들기" 
"""