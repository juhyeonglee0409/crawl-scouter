"""v0.1 합성 fixture 검증 — 실사이트 없이 핵심 로직 단위테스트.

§8 DoD의 일부를 v0.1 범위에서 미리 검증한다.
"""

import sys

sys.path.insert(0, "..")
from rendering import detect_frameworks, judge_rendering_v01
from schemas import (
    MEDIUM,
    STRONG,
    Evidence,
    HttpProbe,
    RenderMode,
    compute_confidence,
    confidence_label,
)

passed = failed = 0


def assert_eq(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}: got={got!r} want={want!r}")


# --- §10 confidence 산출 규칙 ---
print("\n=== §10 confidence 산출 ===")
# 필수 미충족
assert_eq("필수 미충족 → 0.0", compute_confidence(False, []), 0.0)
# 필수 충족, 가점 없음 → base 0.6
assert_eq("필수만 → 0.6", compute_confidence(True, [Evidence("req", STRONG, "required")]), 0.6)
# 필수 + bonus STRONG 1개 → 0.6 + 0.4 = 1.0
assert_eq(
    "필수 + STRONG bonus → 1.0",
    compute_confidence(
        True,
        [
            Evidence("req", STRONG, "required"),
            Evidence("bonus", STRONG, "bonus"),
        ],
    ),
    1.0,
)
# 필수 + bonus MEDIUM → 0.6 + 0.2 = 0.8
c = compute_confidence(
    True,
    [
        Evidence("req", STRONG, "required"),
        Evidence("bonus", MEDIUM, "bonus"),
    ],
)
assert_eq("필수 + MEDIUM bonus → 0.8", round(c, 2), 0.8)
# cap at 1.0
c = compute_confidence(
    True,
    [
        Evidence("req", STRONG, "required"),
        Evidence("b1", STRONG, "bonus"),
        Evidence("b2", STRONG, "bonus"),
        Evidence("b3", STRONG, "bonus"),
    ],
)
assert_eq("cap 1.0", c, 1.0)
# 라벨
assert_eq("고신뢰 라벨", confidence_label(0.85), "고신뢰")
assert_eq("중신뢰 라벨", confidence_label(0.65), "중신뢰")
assert_eq("저신뢰 라벨", confidence_label(0.3), "저신뢰")

# --- §3.4 framework marker 5종 탐지 ---
print("\n=== §3.4 framework marker 탐지 (5종) ===")
fixtures = {
    "Next.js __next_f": '<html><script>self.__next_f.push([1,"data"])</script></html>',
    "Next.js __NEXT_DATA__": '<html><script id="__NEXT_DATA__" type="application/json">{}</script></html>',
    "Nuxt __NUXT__": "<html><script>window.__NUXT__ = {data:[]}</script></html>",
    "SvelteKit __data.json": '<html><script>fetch("/__data.json")</script></html>',
    "React __INITIAL_STATE__": "<html><script>window.__INITIAL_STATE__ = {}</script></html>",
    "JSON-LD": '<html><script type="application/ld+json">{"@context":"https://schema.org"}</script></html>',
}
for name, html in fixtures.items():
    found = detect_frameworks(html)
    assert_eq(f"{name} 탐지", len(found) >= 1, True)
    if found:
        print(f"      → {found[0].label} (strength {found[0].strength})")

# --- framework가 여럿 동시 ---
print("\n=== 복수 마커 동시 ===")
multi = '<html><script>self.__next_f.push([1,"x"])</script><script type="application/ld+json">{}</script></html>'
found = detect_frameworks(multi)
assert_eq("Next.js + JSON-LD 둘 다 탐지", len(found), 2)

# --- 마커 없음 → STATIC_HTML 또는 CSR 판정 ---
print("\n=== 마커 없는 케이스 — STATIC_HTML / CSR 판정 ===")


def make_http_probe(size, body_text=""):
    return HttpProbe(
        final_url="https://example.com/",
        status_code=200,
        redirect_chain=["https://example.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=size,
        response_headers={},
        title="Example",
        meta_description=None,
        elapsed_ms=100,
    )


# 정적 HTML (콘텐츠 풍부)
static_html = "<html><body>" + ("<p>content</p>" * 20) + "</body></html>"
j = judge_rendering_v01(static_html, make_http_probe(len(static_html)), [])
assert_eq("풍부한 HTML → STATIC_HTML", j.value, RenderMode.STATIC_HTML.value)
print(f"      confidence {j.confidence} / evidence: {[e.text for e in j.evidence]}")

# 빈 껍데기 (CSR)
empty_shell = '<html><body><div id="root"></div></body></html>'
j = judge_rendering_v01(empty_shell, make_http_probe(len(empty_shell)), [])
assert_eq("빈 껍데기 → CSR 의심", j.value, RenderMode.CSR.value)
print(f"      confidence {j.confidence}")

# 마커 있음 → v0.2 연결로 HYDRATION_NO_DATA (배열 추출 가능하지만 빈약한 fixture)
# v0.2 연결 후: 마커 + 충분한 데이터 배열이면 SSR_HYDRATED, 아니면 HYDRATION_NO_DATA/ARRAY
nextjs_html = '<html><script>self.__next_f.push([1,"x"])</script>' + ("<p>x</p>" * 10) + "</html>"
fws = detect_frameworks(nextjs_html)
j = judge_rendering_v01(nextjs_html, make_http_probe(len(nextjs_html)), fws)
# 빈약한 fixture라 데이터 배열 추출 실패 → HYDRATION_NO_ARRAY 기대
assert_eq(
    "Next.js 마커 (빈약 fixture) → HYDRATION_NO_ARRAY",
    "HYDRATION_NO_ARRAY" in j.value or "HYDRATION_NO_DATA" in j.value,
    True,
)
print(f"      판정: {j.value}")
print(f"      confidence {j.confidence:.2f} ({confidence_label(j.confidence)})")

# --- 결과 ---
print(f"\n{'=' * 60}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
