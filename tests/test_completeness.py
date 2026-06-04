"""SSR_FULL/PARTIAL 구분 검증 — §3.4/§3.6. totalCount·hasMore로 전부/일부 가르기."""

import json
import sys

sys.path.insert(0, "..")
from rendering import detect_frameworks, judge_rendering_v01
from schemas import HttpProbe

passed = failed = 0


def check(n, c):
    global passed, failed
    if c:
        passed += 1
        print(f"PASS  {n}")
    else:
        failed += 1
        print(f"FAIL  {n}")


def mk(size):
    return HttpProbe("https://x.com/", 200, ["x"], "text/html", "utf-8", size, {}, "T", None, 100)


def judge(html):
    return judge_rendering_v01(html, mk(len(html)), detect_frameworks(html))


rest = [{"id": i, "name": f"R{i}", "rating": 4.0 + i * 0.1, "cuisine": "Thai", "price": 10} for i in range(1, 11)]

# 1) PARTIAL — totalCount가 받은 길이보다 큼
print("=== 1) totalCount > 배열 → PARTIAL ===")
nd1 = {"props": {"pageProps": {"items": rest, "totalCount": 111859}}}
h1 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd1)}</script></body></html>'
j1 = judge(h1)
check("PARTIAL 판정", j1.value.startswith("SSR_PARTIAL"))

# 2) PARTIAL — hasMore: true
print("\n=== 2) hasMore:true → PARTIAL ===")
nd2 = {"props": {"pageProps": {"items": rest, "hasMore": True}}}
h2 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd2)}</script></body></html>'
j2 = judge(h2)
check("PARTIAL 판정", j2.value.startswith("SSR_PARTIAL"))

# 3) FULL — totalCount == 배열 길이
print("\n=== 3) totalCount == 배열 → FULL ===")
nd3 = {"props": {"pageProps": {"items": rest, "totalCount": 10}}}
h3 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd3)}</script></body></html>'
j3 = judge(h3)
check("FULL 판정", j3.value.startswith("SSR_FULL"))

# 4) 신호 없음 → 미확정 (단정 안 함)
print("\n=== 4) 신호 없음 → 미확정 ===")
nd4 = {"props": {"pageProps": {"items": rest}}}
h4 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd4)}</script></body></html>'
j4 = judge(h4)
check("미확정 (FULL/PARTIAL 단정 안 함)", "미확정" in j4.value or "HYDRATED" in j4.value)

# 5) hasMore:false → 일부 아님 (PARTIAL로 오판 안 함)
print("\n=== 5) hasMore:false → PARTIAL 아님 ===")
nd5 = {"props": {"pageProps": {"items": rest, "hasMore": False}}}
h5 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd5)}</script></body></html>'
j5 = judge(h5)
# 판정값이 PARTIAL로 '시작'하는지로 검사 (설명문 안의 'FULL/PARTIAL' 글자에 안 걸리게)
check("hasMore:false → PARTIAL 판정 아님", not j5.value.startswith("SSR_PARTIAL"))

print(f"\n{'=' * 50}\n{passed} PASS / {failed} FAIL")

# 6) 텍스트형 전체개수 (books: "1000 results showing 1 to 20")
print("\n=== 6) 텍스트 totalCount → PARTIAL ===")
from extract_arrays_v0_2 import detect_completeness_signals as _dcs

bt = "<html><body><div>1000 results - showing 1 to 20.</div>"
for _i in range(20):
    bt += f'<article class="product_pod"><a title="B{_i}">x</a></article>'
bt += "</body></html>"
_c = _dcs(bt, 20)
check("텍스트 '1000 results' → partial", _c["verdict"] == "partial")
check("전체개수 1000 추출", _c["total_count"] == 1000)

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
import sys as _s

_s.exit(0 if failed == 0 else 1)
