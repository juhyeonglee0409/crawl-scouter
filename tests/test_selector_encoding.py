"""§3.8 selector 안정성 + §3.9 인코딩 진단 테스트."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from signals_pro import assess_selector_stability, diagnose_encoding

passed = failed = 0


def check(label, condition):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        print(f"FAIL  {label}")
        failed += 1


# ── §3.8 selector 안정성 ──

print("\n=== 난수 클래스 많음 → unstable ===")
html_random = '<div class="css-1a2b3c css-4d5e6f"><span class="sc-AbCdEfGh">text</span></div>' * 5
s = assess_selector_stability(html_random)
check("unstable 판정", s.stability in ("unstable", "mixed"))
check("난수 비율 > 0", s.random_class_ratio > 0)

print("\n=== 시맨틱 클래스 → stable ===")
html_clean = '<div class="product-card"><span class="price">100</span><a class="title">Item</a></div>' * 5
s = assess_selector_stability(html_clean)
check("stable 판정", s.stability == "stable")
check("난수 비율 낮음", s.random_class_ratio < 0.2)

print("\n=== JSON-LD 있으면 unstable → mixed ===")
html_mixed = (
    '<div class="css-1a2b3c css-4d5e6f">x</div>' * 10
    + '<script type="application/ld+json">{"@type":"Product"}</script>'
)
s = assess_selector_stability(html_mixed)
check("JSON-LD → mixed로 완화", s.stability == "mixed")
check("has_json_ld", s.has_json_ld)

print("\n=== data-* 속성 감지 ===")
html_data = '<div class="css-abc123" data-testid="product-list"><span data-price="100">100</span></div>'
s = assess_selector_stability(html_data)
check("data-* 존재", s.has_data_attrs)

print("\n=== 빈 HTML ===")
s = assess_selector_stability("")
check("빈 HTML → unknown", s.stability == "unknown")


# ── §3.9 인코딩 진단 ──

print("\n=== 이모지 감지 ===")
e = diagnose_encoding("상품 🔥 할인", "utf-8")
check("이모지 감지", e.has_emoji)
check("CJK 감지", e.has_cjk)

print("\n=== BOM 감지 ===")
e = diagnose_encoding("hello", "utf-8", raw_bytes=b"\xef\xbb\xbfhello")
check("BOM 감지", e.has_bom)

print("\n=== 비UTF-8 인코딩 ===")
e = diagnose_encoding("content", "euc-kr")
check("비UTF-8 노트", any("UTF-8 아님" in n for n in e.notes))

print("\n=== 깨끗한 UTF-8 ===")
e = diagnose_encoding("plain english text", "utf-8")
check("노트 없음", len(e.notes) == 0)


# ── 요약 ──
print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
