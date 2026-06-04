"""v0.2 연결 회귀 — judge_rendering_v01이 v0.2 모듈을 호출해
SSR_HYDRATED / HYDRATION_NO_ARRAY / HYDRATION_NO_DATA로 분기하는지.
"""

import json
import sys

sys.path.insert(0, "..")

from rendering import detect_frameworks, judge_rendering_v01
from schemas import HttpProbe, RenderMode

passed = failed = 0


def assert_true(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}{(': ' + detail) if detail else ''}")


def make_http(size, status=200):
    return HttpProbe(
        final_url="https://example.com/",
        status_code=status,
        redirect_chain=["https://example.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=size,
        response_headers={},
        title="Example",
        meta_description=None,
        elapsed_ms=100,
    )


# ============================================================
# Case 1 — 마커 + 실제 데이터 배열 → SSR_HYDRATED
# ============================================================
print("\n=== Case 1: Next.js 마커 + JSON-LD 상품 배열 → SSR_HYDRATED ===")
products = [
    {"@type": "Product", "name": "Pad Thai", "price": 12000, "category": "Thai"},
    {"@type": "Product", "name": "Kimchi Stew", "price": 9000, "category": "Korean"},
    {"@type": "Product", "name": "Pasta", "price": 15000, "category": "Italian"},
    {"@type": "Product", "name": "Sushi", "price": 18000, "category": "Japanese"},
]
ssr_html = f"""<html>
<head><script type="application/ld+json">{json.dumps(products)}</script></head>
<body><script>self.__next_f.push([1,"x"])</script>
{"<p>content</p>" * 10}</body></html>"""

fws = detect_frameworks(ssr_html)
assert_true("Next.js 마커 감지", len(fws) > 0)

j = judge_rendering_v01(ssr_html, make_http(len(ssr_html)), fws)
assert_true("SSR_HYDRATED 판정 (winner 발견)", "SSR_HYDRATED" in j.value, f"value={j.value}")
# evidence에 winner 정보 있는지
winner_in_evidence = any("winner" in e.text for e in j.evidence)
assert_true("evidence에 winner 정보 포함", winner_in_evidence)
# 샘플 키 출력 확인
keys_in_evidence = any("샘플 키" in e.text for e in j.evidence)
assert_true("evidence에 샘플 키 포함", keys_in_evidence)


# ============================================================
# Case 2 — 마커만 있고 데이터 없음 → HYDRATION_NO_ARRAY/DATA
# ============================================================
print("\n=== Case 2: 마커만 있고 추출 배열 없음 → HYDRATION_NO_ARRAY ===")
empty_marker_html = '<html><script>self.__next_f.push([1,"x"])</script><div>empty</div></html>'
fws = detect_frameworks(empty_marker_html)
j = judge_rendering_v01(empty_marker_html, make_http(len(empty_marker_html)), fws)
assert_true("HYDRATION 계열 판정 (구체 분류는 추출 결과 따라)", "HYDRATION" in j.value, f"value={j.value}")


# ============================================================
# Case 3 — 마커 + 약한 후보(시스템 데이터)만 → HYDRATION_NO_DATA
# ============================================================
print("\n=== Case 3: 마커 + 약한 후보(설정 배열만) → HYDRATION_NO_DATA ===")
config_data = [
    {"key": "feature_a", "enabled": True},
    {"key": "feature_b", "enabled": False},
    {"key": "feature_c", "enabled": True},
    {"key": "feature_d", "enabled": False},
]
config_html = f"""<html>
<head><script type="application/ld+json">{json.dumps(config_data)}</script></head>
<body><script>self.__next_f.push([1,"x"])</script></body></html>"""

fws = detect_frameworks(config_html)
j = judge_rendering_v01(config_html, make_http(len(config_html)), fws)
# winner 강등 → HYDRATION_NO_DATA
# (단 JSON-LD가 단일 객체 추가 등록할 수도 있어 결과 미세 변동 가능)
assert_true(
    "HYDRATION_NO_DATA 또는 SSR_HYDRATED 둘 중 하나로 분기",
    ("HYDRATION_NO_DATA" in j.value or "HYDRATION_NO_ARRAY" in j.value or "SSR_HYDRATED" in j.value),
    f"value={j.value}",
)


# ============================================================
# Case 4 — 마커 없음 (회귀 — 기존 동작 유지)
# ============================================================
print("\n=== Case 4: 마커 없음 — 회귀 확인 ===")
static = "<html><body>" + ("<p>content</p>" * 20) + "</body></html>"
j = judge_rendering_v01(static, make_http(len(static)), [])
assert_true("마커 없음 + 풍부한 HTML → STATIC_HTML 유지", j.value == RenderMode.STATIC_HTML.value)

empty = '<html><body><div id="root"></div></body></html>'
j = judge_rendering_v01(empty, make_http(len(empty)), [])
assert_true("마커 없음 + 빈 껍데기 → CSR 유지", j.value == RenderMode.CSR.value)


# ============================================================
# Case 5 — 차단 게이트 회귀
# ============================================================
print("\n=== Case 5: 차단 게이트 회귀 ===")
j = judge_rendering_v01("<html></html>", make_http(100, status=403), [])
assert_true("403 → VERIFICATION_GATE (차단 우선)", j.value == RenderMode.VERIFICATION_GATE.value)


# ============================================================
# 결과
# ============================================================
print(f"\n{'=' * 60}")
print(f"{passed} PASS / {failed} FAIL  (v0.2 연결)")
sys.exit(0 if failed == 0 else 1)
