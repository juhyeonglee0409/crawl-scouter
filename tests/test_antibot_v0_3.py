"""§3.3 제공자 식별 + Unknown Mitigation 테스트 — 합성 fixture.

DoD 대응:
  · Cloudflare 시그니처 → 제공자 식별
  · DataDome 시그니처 → 제공자 식별
  · Vercel 시그니처 → 제공자 식별
  · Unknown Mitigation AND: 403 + 본문 비정상 → Unknown
  · tarpit 단독(200, 느림) → 분류 안 함
  · 403 단독(정상 본문) → 제공자 미식별, Unknown 아님
  · 정상 페이지 → 제공자 없음
  · MEDIUM 2개 합산 → 제공자 확정
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import detect_access_control_provider, detect_gate, detect_unknown_mitigation
from rendering import detect_frameworks, judge_rendering_v01
from schemas import HttpProbe, RenderMode

passed = failed = 0


def check(label, condition):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        print(f"FAIL  {label}")
        failed += 1


def make_http(status, size, headers=None, title=None, redirects=None, elapsed=100):
    return HttpProbe(
        final_url="https://example.com/",
        status_code=status,
        redirect_chain=redirects or ["https://example.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=size,
        response_headers=headers or {},
        title=title,
        meta_description=None,
        elapsed_ms=elapsed,
    )


# ── 제공자 식별: Cloudflare (STRONG 헤더) ──
print("\n=== Cloudflare — cf-mitigated 헤더 (STRONG) ===")
cf_headers = {"cf-mitigated": "challenge", "server": "cloudflare", "cf-ray": "abc123"}
cf_html = "<html><title>Just a moment...</title><body>Checking your browser. Ray ID: abc123</body></html>"
prov, sigs, _ = detect_access_control_provider(cf_headers, cf_html)
check("Cloudflare 식별", prov == "Cloudflare")
check("header:cf-mitigated 시그널", "header:cf-mitigated" in sigs)

blk = detect_gate(make_http(403, len(cf_html), cf_headers, "Just a moment..."), cf_html, "Just a moment...")
check("detect_gate provider == Cloudflare", blk.provider == "Cloudflare")
check("access_restricted", blk.access_restricted)


# ── 제공자 식별: DataDome (STRONG 헤더) ──
print("\n=== DataDome — x-datadome 헤더 (STRONG) ===")
dd_headers = {"x-datadome": "1", "Set-Cookie": "datadome=abc123; path=/"}
dd_html = "<html><body>blocked by dd.js</body></html>"
prov, sigs, _ = detect_access_control_provider(dd_headers, dd_html)
check("DataDome 식별", prov == "DataDome")


# ── 제공자 식별: Vercel (STRONG 헤더) ──
print("\n=== Vercel — x-vercel-mitigated 헤더 (STRONG) ===")
vc_headers = {"x-vercel-mitigated": "1"}
vc_html = "<html><title>Security Checkpoint</title><body>" + ("x" * 31000) + "</body></html>"
prov, sigs, _ = detect_access_control_provider(vc_headers, vc_html)
check("Vercel 식별", prov == "Vercel")


# ── 제공자 식별: MEDIUM 2개 합산 (server:cloudflare + body:just a moment) ──
print("\n=== MEDIUM 합산 — STRONG 없이 MEDIUM 2개 → 확정 ===")
med_headers = {"server": "cloudflare"}  # MEDIUM
med_html = "<html><body>just a moment please</body></html>"  # body MEDIUM
prov, sigs, _ = detect_access_control_provider(med_headers, med_html)
check("MEDIUM 2개 → Cloudflare 확정", prov == "Cloudflare")


# ── 정상 Cloudflare CDN 페이지: server+cf-ray만으로 challenge 오판 금지 ──
print("\n=== Cloudflare CDN 정상 응답 → 차단 오탐 금지 ===")
cdn_headers = {"server": "cloudflare", "cf-ray": "abc123"}
cdn_html = "<html><head><title>Products</title></head><body>" + "<p>product content</p>" * 10 + "</body></html>"
cdn_http = make_http(200, len(cdn_html), cdn_headers, "Products")
prov, sigs, _ = detect_access_control_provider(cdn_headers, cdn_html)
check("CDN provider 신호는 식별 가능", prov == "Cloudflare")
blk = detect_gate(cdn_http, cdn_html, "Products")
check("server+cf-ray 단독 → access_restricted False", not blk.access_restricted)
j = judge_rendering_v01(cdn_html, cdn_http, detect_frameworks(cdn_html))
check("server+cf-ray 단독 → VERIFICATION_GATE 아님", j.value != RenderMode.VERIFICATION_GATE.value)


# ── MEDIUM 1개 단독 → 제공자 미식별 ──
print("\n=== MEDIUM 1개 단독 → 미식별 ===")
one_headers = {"server": "cloudflare"}  # MEDIUM 1개
one_html = "<html><body>normal content</body></html>"  # body 매칭 없음
prov, sigs, _ = detect_access_control_provider(one_headers, one_html)
check("MEDIUM 1개 단독 → None", prov is None)


# ── Unknown Mitigation AND: 403 + 본문 비정상(작음) ──
print("\n=== Unknown Mitigation — 403 + 본문 작음 ===")
uk_http = make_http(403, 500)  # 500B < 2KB
uk_html = "<html><body>denied</body></html>"
is_unk, reasons = detect_unknown_mitigation(uk_http, uk_html, provider_identified=False)
check("Unknown Mitigation 감지", is_unk)
check("보조 신호에 본문 비정상", any("본문" in r for r in reasons))


# ── Unknown Mitigation AND: 403 + JS-only 본문(텍스트 요소 없음) ──
print("\n=== Unknown Mitigation — 403 + JS-only ===")
js_http = make_http(403, 5000)
js_html = '<html><body><script>eval("...")</script></body></html>'
is_unk, reasons = detect_unknown_mitigation(js_http, js_html, provider_identified=False)
check("JS-only → Unknown Mitigation", is_unk)


# ── Unknown Mitigation AND: 403 + 비정상 redirect ──
print("\n=== Unknown Mitigation — 403 + 긴 redirect ===")
rd_http = make_http(403, 3000, redirects=["a", "b", "c", "d", "e"])
rd_html = "<html><body><p>some text</p><p>more text</p></body></html>"
is_unk, reasons = detect_unknown_mitigation(rd_http, rd_html, provider_identified=False)
check("긴 redirect → Unknown Mitigation", is_unk)


# ── 비분류: tarpit 단독 (200, 느림) → Unknown 아님 ──
print("\n=== tarpit 단독 (200) → 분류 안 함 ===")
tp_http = make_http(200, 3000, elapsed=8000)  # 느림
tp_html = "<html><body><p>loading</p></body></html>"
is_unk, _ = detect_unknown_mitigation(tp_http, tp_html, provider_identified=False)
check("tarpit 200 → Unknown 아님", not is_unk)

blk = detect_gate(tp_http, tp_html, None)
check("tarpit 200 → access_restricted False", not blk.access_restricted)


# ── 비분류: 403 단독 + 정상 본문 → Unknown 아님 (AND 불충족) ──
print("\n=== 403 + 정상 본문 → Unknown 아님 ===")
f403_http = make_http(403, 8000)
f403_html = "<html><body>" + "<p>paragraph</p>" * 10 + "</body></html>"
is_unk, _ = detect_unknown_mitigation(f403_http, f403_html, provider_identified=False)
check("403 + 정상 본문 → Unknown 아님 (AND 불충족)", not is_unk)


# ── 제공자 식별됨 → Unknown Mitigation 건너뜀 ──
print("\n=== 제공자 식별 시 → Unknown 스킵 ===")
is_unk, _ = detect_unknown_mitigation(uk_http, uk_html, provider_identified=True)
check("제공자 있으면 Unknown 안 함", not is_unk)


# ── 정상 페이지 → 전부 음성 ──
print("\n=== 정상 페이지 → 전부 음성 ===")
ok_http = make_http(200, 5000)
ok_html = "<html><body>" + "<p>real content</p>" * 20 + "</body></html>"
prov, _, _ = detect_access_control_provider({}, ok_html)
check("정상 → 제공자 None", prov is None)
blk = detect_gate(ok_http, ok_html, "Welcome")
check("정상 → access_restricted False", not blk.access_restricted)
check("정상 → provider None", blk.provider is None)
check("정상 → Unknown 아님", not blk.is_unknown_mitigation)


# ── 요약 ──
print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
