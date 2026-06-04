"""_find_big_array 검증용 합성 fixture.

원칙: "정답을 우리가 아는" 가짜 데이터.
foodpanda 같은 음식배달 사이트를 본떠, 한 페이지의 script 안에 여러 배열이
섞여 있는 상황을 모사한다. 이 중 '진짜 수집 대상 데이터'는 단 하나(restaurants)고,
나머지는 데이터처럼 생겼지만 가치 없는 함정들이다.

명세 §8 DoD: "광고배열+데이터배열 섞인 fixture → 데이터 배열만 선택(오탐 0)".
명세 §3.4 선택규칙: 길이 단독 금지. 스키마 균일·의미있는 키·값 분포로 종합 판정.

주의: 모두 합성 데이터다. foodpanda 실측 아님.
"""

# ── 정답: 진짜 데이터 배열 (식당 목록) ──
# 특징: 균일한 스키마, 의미있는 키(name/rating/cuisine...), 값이 다양(텍스트·숫자·불리언 섞임)
REAL_RESTAURANTS = [
    {"id": 1011, "name": "Nasi Lemak Wanjo", "rating": 4.6, "cuisine": "Malaysian", "deliveryFee": 2.5, "isOpen": True},
    {"id": 1012, "name": "Pizza Hut KLCC", "rating": 4.1, "cuisine": "Pizza", "deliveryFee": 3.0, "isOpen": True},
    {
        "id": 1013,
        "name": "Sushi King Pavilion",
        "rating": 4.4,
        "cuisine": "Japanese",
        "deliveryFee": 4.5,
        "isOpen": False,
    },
    {"id": 1014, "name": "Mamak Corner SS2", "rating": 4.8, "cuisine": "Indian", "deliveryFee": 1.5, "isOpen": True},
    {"id": 1015, "name": "Burger Lab", "rating": 4.2, "cuisine": "Burgers", "deliveryFee": 3.5, "isOpen": True},
    {"id": 1016, "name": "Boat Noodle", "rating": 4.0, "cuisine": "Thai", "deliveryFee": 2.0, "isOpen": False},
]

# ── 함정 1: i18n 테이블 (다국어 번역) ──
# 함정 포인트: 항목 수는 진짜 데이터보다 많다(길이로는 1등). 하지만 값이 단조로움(전부 문자열),
# 키도 의미가 빈약(label/text).
TRAP_I18N = [
    {"key": "btn.order", "text": "Order Now"},
    {"key": "btn.cancel", "text": "Cancel"},
    {"key": "btn.confirm", "text": "Confirm"},
    {"key": "nav.home", "text": "Home"},
    {"key": "nav.cart", "text": "Cart"},
    {"key": "nav.account", "text": "Account"},
    {"key": "msg.empty", "text": "Your cart is empty"},
    {"key": "msg.welcome", "text": "Welcome back"},
    {"key": "label.delivery", "text": "Delivery"},
    {"key": "label.pickup", "text": "Pickup"},
]

# ── 함정 2: config 배열 (UI 설정값) ──
# 함정 포인트: 스키마는 균일(기계가 만든 것처럼 보임). 하지만 키가 설정성(key/value/enabled),
# 값이 단조(불리언·짧은 코드).
TRAP_CONFIG = [
    {"key": "darkMode", "value": False, "enabled": True},
    {"key": "showPromoBanner", "value": True, "enabled": True},
    {"key": "mapProvider", "value": "google", "enabled": True},
    {"key": "defaultZoom", "value": 14, "enabled": True},
]

# ── 함정 3: 광고 슬롯 배열 ──
# 함정 포인트: 객체 배열이라 진짜 데이터랑 닮음. 하지만 키가 광고성(slot/size/campaignId).
TRAP_ADS = [
    {"slot": "top_banner", "size": "970x250", "campaignId": "CAMP_8821"},
    {"slot": "sidebar", "size": "300x600", "campaignId": "CAMP_9032"},
    {"slot": "footer", "size": "728x90", "campaignId": "CAMP_7741"},
]

# ── 함정 4: 추천 검색어 (단순 문자열 배열) ──
# 함정 포인트: 객체조차 아닌 평평한 문자열 배열. 스키마라 할 게 없음.
TRAP_SEARCH_TERMS = ["pizza", "nasi lemak", "sushi", "burger", "thai", "halal", "24 hours"]


# 코드에 넘길 형태: "이 페이지에서 추출된 배열 후보들"
# 실제로는 script 파싱으로 뽑지만, 지금은 이미 뽑힌 상태를 가정.
ALL_CANDIDATES = {
    "restaurants": REAL_RESTAURANTS,  # ← 정답
    "i18n": TRAP_I18N,
    "config": TRAP_CONFIG,
    "ads": TRAP_ADS,
    "searchTerms": TRAP_SEARCH_TERMS,
}

# 정답 키 — 채점용
CORRECT_ANSWER = "restaurants"
