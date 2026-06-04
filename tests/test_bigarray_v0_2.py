"""find_big_array 검증 — 명세 §8 DoD.

"광고배열+데이터배열 섞인 fixture → 데이터 배열만 선택(오탐 0)"
"""

import sys

sys.path.insert(0, "..")
from bigarray_v0_2 import (
    find_big_array,
    score_meaningful_keys,
    score_schema_uniformity,
    score_value_diversity,
)
from fixtures_bigarray import ALL_CANDIDATES, CORRECT_ANSWER

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}")


print("=== 신호별 동작 ===")
# 신호1: 문자열 배열은 균일함 0
check("문자열 배열 → 균일함 0", score_schema_uniformity(["a", "b", "c"]) == 0.0)
# 신호1: 같은 키 dict 배열은 균일함 1
check("균일 dict → 균일함 1.0", score_schema_uniformity([{"x": 1}, {"x": 2}]) == 1.0)
# 신호2: 가치 키 있으면 양수
check("name/price 키 → 의미키 > 0", score_meaningful_keys([{"name": "a", "price": 1}]) > 0)
# 신호2: 노이즈 키만이면 0
check("key/value/enabled → 의미키 0", score_meaningful_keys([{"key": "a", "value": 1, "enabled": True}]) == 0.0)
# 신호3: 단일 타입 단조 배열은 낮음
check("불리언만 → 값분포 낮음", score_value_diversity([{"f": True}, {"f": False}, {"f": True}]) < 0.6)

print("\n=== 종합 선택 (핵심 DoD) ===")
result = find_big_array(ALL_CANDIDATES)
check("정답 배열 선택 (오탐 0)", result["winner"] == CORRECT_ANSWER)
check("정답이 2등과 충분히 벌어짐(>0.2)", result["ranked"][0][1] - result["ranked"][1][1] > 0.2)
check("최장 배열(i18n)이 길이로 안 뽑힘", result["winner"] != "i18n")
check("문자열 배열(searchTerms) 최하위", result["ranked"][-1][0] == "searchTerms")

print("\n=== 함정별 개별 확인 ===")
scores = {name: s for name, s, _, _ in result["ranked"]}
check("config가 정답보다 낮음", scores["config"] < scores["restaurants"])
check("ads가 정답보다 낮음", scores["ads"] < scores["restaurants"])
check("i18n이 정답보다 낮음", scores["i18n"] < scores["restaurants"])


print("\n=== 중복 후보 회귀 (① winner 선택) ===")
menu_like = [
    {"name": "Products", "url": "/products"},
    {"name": "New arrivals", "url": "/products/new"},
    {"name": "Sale", "url": "/products/sale"},
]
real_products = [
    {
        "id": 1,
        "name": "Product A",
        "price": 9.99,
        "currency": "USD",
        "brand": "Acme",
        "sku": "A-001",
        "ratingValue": 4.5,
        "description": "A item",
        "url": "/products/a",
        "image": "a.jpg",
    },
    {
        "id": 2,
        "name": "Product B",
        "price": 19.99,
        "currency": "USD",
        "brand": "Acme",
        "sku": "B-001",
        "ratingValue": 4.2,
        "description": "B item",
        "url": "/products/b",
        "image": "b.jpg",
    },
    {
        "id": 3,
        "name": "Product C",
        "price": 29.99,
        "currency": "USD",
        "brand": "Beta",
        "sku": "C-001",
        "ratingValue": 4.7,
        "description": "C item",
        "url": "/products/c",
        "image": "c.jpg",
    },
]
check(
    "가치 키 많은 products가 메뉴보다 의미키 높음",
    score_meaningful_keys(real_products) > score_meaningful_keys(menu_like),
)
dup_result = find_big_array({"menu": menu_like, "products": real_products})
check("중복 후보 중 products winner", dup_result["winner"] == "products")

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
