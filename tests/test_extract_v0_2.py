"""extract_array_candidates + find_big_array 통합 검증.

실제 HTML 모양(JSON-LD / __NEXT_DATA__ / __next_f 중첩)을 합성해서,
추출 → 점수 선택까지 전체 파이프라인이 진짜 데이터 배열을 골라내는지 본다.
모두 합성 데이터. 실측 아님.
"""

import json
import sys

sys.path.insert(0, "..")
from bigarray_v0_2 import find_big_array
from extract_arrays_v0_2 import extract_array_candidates

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}")


# 진짜 데이터 배열 (식당) + 함정(메뉴 카테고리 = 단조)
restaurants = [
    {
        "id": i,
        "name": f"Restaurant {i}",
        "rating": 4.0 + (i % 5) * 0.1,
        "cuisine": ["Thai", "Malay", "Indian", "Pizza", "Japanese"][i % 5],
        "isOpen": i % 2 == 0,
    }
    for i in range(1, 9)
]
categories = [{"key": f"cat{i}", "enabled": True} for i in range(1, 6)]

# === 케이스 1: __NEXT_DATA__ (깔끔한 JSON) ===
print("=== 1) __NEXT_DATA__ ===")
next_data = {"props": {"pageProps": {"restaurants": restaurants, "categories": categories}}}
html1 = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script></body></html>'
cands1 = extract_array_candidates(html1)
check("배열 후보 추출됨", len(cands1) >= 1)
r1 = find_big_array(cands1)
winner_arr = cands1.get(r1["winner"], [])
check("식당 배열이 선택됨 (8개·name/rating 있음)", len(winner_arr) == 8 and "name" in winner_arr[0])

# === 케이스 2: JSON-LD ===
print("\n=== 2) JSON-LD ===")
jsonld = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": restaurants}
html2 = f'<html><head><script type="application/ld+json">{json.dumps(jsonld)}</script></head></html>'
cands2 = extract_array_candidates(html2)
check("JSON-LD에서 배열 추출됨", len(cands2) >= 1)
r2 = find_big_array(cands2)
check("식당 배열 선택됨", len(cands2.get(r2["winner"], [])) == 8)

# === 케이스 3: __next_f 중첩 (문자열 안 JSON) ===
print("\n=== 3) __next_f 중첩 ===")
inner = json.dumps({"restaurants": restaurants})
# __next_f.push([1, "<문자열로 인코딩된 JSON>"]) 모양
html3 = f"<html><body><script>self.__next_f=self.__next_f||[];self.__next_f.push([1,{json.dumps(inner)}])</script></body></html>"
cands3 = extract_array_candidates(html3)
check("중첩 JSON에서 배열 추출됨", len(cands3) >= 1)
if cands3:
    r3 = find_big_array(cands3)
    check("식당 배열 선택됨", len(cands3.get(r3["winner"], [])) == 8)
else:
    check("식당 배열 선택됨", False)

# === 케이스 4: 데이터 없는 HTML ===
print("\n=== 4) 데이터 없는 페이지 ===")
html4 = '<html><body><p>Hello</p><script>console.log("hi")</script></body></html>'
cands4 = extract_array_candidates(html4)
check("빈 페이지 → 후보 없음", len(cands4) == 0)


# === HTML 구조형 데이터 추출 (형태 A — quotes/books 같은 옛날식 SSR) ===
print("\n=== 5) HTML 구조 데이터 (반복 요소) ===")
from bigarray_v0_2 import find_big_array as _fba
from extract_arrays_v0_2 import extract_array_candidates as _eac

qhtml = "<html><body>"
for i, a in enumerate(["Einstein", "Rowling", "Kennedy", "Twain", "Austen", "Poe"]):
    qhtml += f'<div class="quote"><span class="text">Quote {i}</span><small class="author">{a}</small><div class="tags"><a class="tag">life</a></div></div>'
qhtml += '<div class="nav"><a>Home</a></div><div class="nav"><a>Login</a></div><div class="nav"><a>About</a></div>'
qhtml += "</body></html>"
qc = _eac(qhtml)
check("HTML 반복요소 추출됨", any("quote" in k for k in qc))
qr = _fba(qc)
check("명언 배열이 winner (nav 아님)", "quote" in (qr["winner"] or ""))
check("명언 항목에 author 키 있음", any("author" in (v[0] if v else {}) for k, v in qc.items() if "quote" in k))


# === 마커 없는 HTML 구조 데이터 — judge 흐름 전체 검증 (실검증 빈틈) ===
print("\n=== 6) 마커없는 HTML 데이터 → SSR (전체 흐름) ===")
from rendering import detect_frameworks as _df
from rendering import judge_rendering_v01 as _jr
from schemas import HttpProbe as _HP

_h = "<html><body>"
for _i, _a in enumerate(["Einstein", "Rowling", "Kennedy", "Twain", "Austen", "Poe"]):
    _h += f'<div class="quote"><span class="text">Q{_i} text here.</span><small class="author">{_a}</small></div>'
_h += "</body></html>"
_j = _jr(_h, _HP("https://x.com/", 200, ["x"], "text/html", "utf-8", len(_h), {}, "T", None, 100), _df(_h))
check("마커없는 HTML → SSR 판정", _j.value.startswith("SSR"))
check("마커없는 HTML → unknown/static 아님", _j.value not in ("unknown", "static_html"))


# === books 구조 (article.product_pod, title속성+price_color class) ===
print("\n=== 7) books 구조 데이터 추출 ===")
bhtml = '<html><body><ol class="row">'
for _i in range(20):
    bhtml += f'<li class="col-xs-6"><article class="product_pod"><h3><a href="b{_i}.html" title="Book Title {_i}">Book {_i}</a></h3><div class="product_price"><p class="price_color">GBP{10 + _i}.99</p><p class="instock availability">In stock</p></div></article></li>'
bhtml += "</ol></body></html>"
bc = extract_array_candidates(bhtml)
bwin = find_big_array(bc)
check("books article 추출+winner 선정", bwin["winner"] is not None)
bwarr = bc.get(bwin["winner"], [{}])
check("books 항목에 name 키 (title속성에서)", "name" in bwarr[0])
check("books 항목에 price 키 (price_color 정규화)", "price" in bwarr[0])

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
