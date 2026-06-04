"""팀 리뷰 5개 약점 수정에 대한 회귀 테스트.

각 fixture는 *해당 약점이 노출되는 케이스*로 짜여졌고, 수정 전엔 실패하거나
잘못된 결과를 내야 하고, 수정 후엔 의도된 행동을 해야 한다.
"""

import sys

sys.path.insert(0, "..")

from bigarray_v0_2 import (
    NOISE_KEYS,
    VALUABLE_KEYS,
    find_big_array,
    score_meaningful_keys,
    score_value_diversity,
)
from extract_arrays_v0_2 import extract_array_candidates

passed = failed = 0


def assert_true(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}{(': ' + detail) if detail else ''}")


# ============================================================
# 약점 #1 — 승자 점수 절대 임계값
# ============================================================
print("\n=== #1 절대 임계값 — 약한 후보만 있으면 winner=None ===")
# 광고/설정 같은 약한 후보만 있는 케이스
weak_only = {
    "ads": [{"slot": "a", "enabled": True}, {"slot": "b", "enabled": False}, {"slot": "c", "enabled": True}],
    "flags": [{"key": "x", "value": True}, {"key": "y", "value": False}, {"key": "z", "value": True}],
}
result = find_big_array(weak_only)
assert_true(
    "약한 후보만 → 강등됨 (no_meaningful_keys)",
    result["below_threshold"] == "no_meaningful_keys",
    f"reason={result['below_threshold']}, top_score={result['winner_score']:.3f}",
)
assert_true("약한 후보만 → winner=None (강등)", result["winner"] is None)

# 강한 후보가 섞이면 winner 선출
mixed = {
    "ads": [{"slot": "a", "enabled": True}, {"slot": "b", "enabled": False}, {"slot": "c", "enabled": True}],
    "products": [
        {"name": "Pad Thai", "price": 12000, "category": "Thai", "rating": 4.5},
        {"name": "Kimchi Stew", "price": 9000, "category": "Korean", "rating": 4.7},
        {"name": "Pasta", "price": 15000, "category": "Italian", "rating": 4.2},
    ],
}
result = find_big_array(mixed)
assert_true(
    "강한 후보 섞이면 winner=products",
    result["winner"] == "products",
    f"winner={result['winner']}, score={result['winner_score']:.3f}",
)
assert_true("강한 후보의 below_threshold=None (강등 안 됨)", result["below_threshold"] is None)


# ============================================================
# 약점 #2 — size·color VALUABLE/NOISE 충돌 해소
# ============================================================
print("\n=== #2 size·color 충돌 해소 — NOISE 쪽만 유지 ===")
assert_true("'size'가 VALUABLE에서 제거됨", "size" not in VALUABLE_KEYS)
assert_true("'color'가 VALUABLE에서 제거됨", "color" not in VALUABLE_KEYS)
assert_true("'size'는 NOISE에 유지", "size" in NOISE_KEYS)
assert_true("'color'는 NOISE에 유지", "color" in NOISE_KEYS)

# 의류 데이터: name·price·brand·sku로 변별력 충분 (size·color 없어도)
clothes = [
    {"name": "Shirt", "price": 39000, "brand": "X", "sku": "S001"},
    {"name": "Pants", "price": 59000, "brand": "Y", "sku": "P001"},
    {"name": "Jacket", "price": 129000, "brand": "Z", "sku": "J001"},
]
clothes_score = score_meaningful_keys(clothes)
assert_true("의류(name·price·brand·sku)는 변별력 유지", clothes_score > 0.5, f"score={clothes_score:.3f}")

# 광고 슬롯: size·color 잡혀서 노이즈로 강등
ads = [
    {"slot": "a", "size": "728x90", "color": "#fff"},
    {"slot": "b", "size": "300x250", "color": "#000"},
]
ads_score = score_meaningful_keys(ads)
assert_true("광고 슬롯(slot·size·color)은 노이즈 강등", ads_score < 0.3, f"score={ads_score:.3f}")


# ============================================================
# 약점 #3 — 한국어 키
# ============================================================
print("\n=== #3 한국어 키 인식 ===")
for k in ["이름", "가격", "평점", "상품명", "카테고리"]:
    assert_true(f"'{k}' 한국어 키 등록됨", k in VALUABLE_KEYS)

korean_data = [
    {"이름": "김치찌개", "가격": 9000, "평점": 4.5, "카테고리": "한식"},
    {"이름": "된장찌개", "가격": 8000, "평점": 4.3, "카테고리": "한식"},
    {"이름": "비빔밥", "가격": 10000, "평점": 4.7, "카테고리": "한식"},
]
ko_score = score_meaningful_keys(korean_data)
assert_true("한국어 키 데이터 → 의미키 점수 우수", ko_score > 0.5, f"score={ko_score:.3f}")


# ============================================================
# 약점 #4 — value_diversity 중첩 dict 처리
# ============================================================
print("\n=== #4 중첩 dict 값의 고유성 부풀림 방지 ===")
# 같은 플래그 객체가 반복되는 노이즈 — 평면 값 고유성이 낮아야
flag_noise = [
    {"key": "a", "config": {"on": True, "level": 1}},
    {"key": "b", "config": {"on": True, "level": 1}},
    {"key": "c", "config": {"on": True, "level": 1}},
]
score = score_value_diversity(flag_noise)
# 중첩 dict 부풀림이 있던 시절엔 0.8+ 나오던 케이스 — 평면만 보면 낮아짐
assert_true("플래그 노이즈 → 중첩 dict 무시, 낮은 다양성", score < 0.7, f"score={score:.3f}")

# 실데이터: 평면 값에 다양성이 있으면 정상 점수
real_data = [
    {"name": "A", "price": 100, "stock": True, "tags": ["new"]},
    {"name": "B", "price": 200, "stock": False, "tags": ["sale"]},
    {"name": "C", "price": 300, "stock": True, "tags": ["new", "hot"]},
]
score = score_value_diversity(real_data)
assert_true("실데이터(평면 값 다양) → 점수 유지", score > 0.5, f"score={score:.3f}")

# 모든 값이 중첩인 극단 — 보류 점수 (type_score * 0.5)
all_nested = [
    {"a": {"x": 1}, "b": [1, 2]},
    {"a": {"x": 2}, "b": [3, 4]},
    {"a": {"x": 3}, "b": [5, 6]},
]
score = score_value_diversity(all_nested)
assert_true("모든 값이 중첩 → 보류 점수(낮음)", 0.0 <= score <= 0.5, f"score={score:.3f}")


# ============================================================
# 약점 #5 — JSON-LD 단일 객체 처리
# ============================================================
print("\n=== #5 JSON-LD 단일 객체를 후보로 등록 ===")
# 상세 페이지의 단일 상품 (Schema.org Product)
single_product_html = """<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Product","name":"좋은 상품",
 "price":29900,"brand":"X","sku":"SKU-001","ratingValue":4.5}
</script>
</head><body></body></html>"""

cands = extract_array_candidates(single_product_html)
assert_true("단일 JSON-LD 객체가 후보로 등록됨", len(cands) > 0, f"len(cands)={len(cands)}")
# 길이-1 배열로 등록됐는지
has_single = any(len(arr) == 1 and "@type" in arr[0] for arr in cands.values())
assert_true("단일 객체가 길이-1 배열로 감싸짐", has_single)

# 단일 후보가 find_big_array에서 평가되는지
# (점수 자체는 단일 객체라 낮을 수 있으니 score 절대값보다는 처리 자체를 봄)
result = find_big_array(cands)
assert_true("단일 객체 후보도 ranked에 들어감", len(result["ranked"]) > 0)


# ============================================================
# 결과
# ============================================================
print(f"\n{'=' * 60}")
print(f"{passed} PASS / {failed} FAIL  (팀 리뷰 5개 약점 회귀)")
sys.exit(0 if failed == 0 else 1)
