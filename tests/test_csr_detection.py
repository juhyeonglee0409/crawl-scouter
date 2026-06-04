"""CSR 감지 검증 — 실사이트(foodpanda)에서 발견된 빈틈. 명세 §3.4 CSR / §8 DoD.

winner가 임계값을 넘겨도 메타데이터·길이1이면 CSR_SUSPECTED로 판정하는가.
"""

import json
import sys

sys.path.insert(0, "..")
from rendering import detect_frameworks, judge_rendering_v01
from schemas import HttpProbe

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}")


def make_http(size, title="T"):
    return HttpProbe(
        final_url="https://x.com/",
        status_code=200,
        redirect_chain=["https://x.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=size,
        response_headers={},
        title=title,
        meta_description=None,
        elapsed_ms=100,
    )


def judge(html):
    return judge_rendering_v01(html, make_http(len(html)), detect_frameworks(html))


# 1) foodpanda 재현: JSON-LD 메타데이터만 (식당 배열 없음) → CSR_SUSPECTED
print("=== 1) 메타데이터만 (foodpanda 재현) ===")
meta_only = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    "url": "https://foodpanda.my",
    "publisher": {"@type": "Org", "name": "fp"},
}
html1 = f'<html><head><script type="application/ld+json">{json.dumps(meta_only)}</script></head><body><script>self.__next_f=[]</script></body></html>'
j1 = judge(html1)
check("메타데이터만 → CSR_SUSPECTED", j1.value.startswith("CSR_SUSPECTED"))
check("CSR은 고신뢰 아님 (confidence<=0.5)", j1.confidence <= 0.5)

# 2) 진짜 식당 배열 → SSR_HYDRATED 유지 (회귀 방지)
print("\n=== 2) 진짜 데이터 배열 (회귀) ===")
rest = [{"id": i, "name": f"R{i}", "rating": 4.0 + i * 0.1, "cuisine": "Thai", "price": 10} for i in range(1, 9)]
nd = {"props": {"pageProps": {"restaurants": rest}}}
html2 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script></body></html>'
j2 = judge(html2)
check("진짜 데이터 → SSR_HYDRATED", j2.value.startswith("SSR_HYDRATED"))

# 3) 길이1이지만 가치 키 충실 (상세페이지) → CSR로 오판 안 함
print("\n=== 3) 상세페이지 보호 (길이1+가치키) ===")
detail = {"@context": "https://schema.org", "@type": "Product", "name": "Nasi Lemak Set", "price": 12.5, "rating": 4.6}
# 단일 객체를 배열로 감싼 형태가 추출되도록 itemList 형태로
single_list = {
    "@context": "https://schema.org",
    "@type": "ItemList",
    "itemListElement": [{"name": "Nasi Lemak", "price": 12.5, "rating": 4.6, "id": 1}],
}
html3 = f'<html><head><script type="application/ld+json">{json.dumps(single_list)}</script></head></html>'
j3 = judge(html3)
# 길이1이지만 name/price/rating 있으므로 CSR로 단정하면 안 됨
check("길이1+가치키 → CSR 오판 안 함", not j3.value.startswith("CSR_SUSPECTED"))

# 4) 마커 있으나 배열 추출 실패 → HYDRATION_NO_ARRAY
print("\n=== 4) 마커 있으나 배열 없음 (회귀) ===")
html4 = '<html><body><script>self.__next_f=self.__next_f||[];self.__next_f.push([1,"just text, no array"])</script></body></html>'
j4 = judge(html4)
check("마커+배열없음 → HYDRATION_NO_ARRAY", "NO_ARRAY" in j4.value or "NO_DATA" in j4.value)

print(f"\n{'=' * 50}\n{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
