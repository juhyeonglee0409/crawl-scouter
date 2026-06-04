"""§3.3 차단 게이트 검증 — 명세 §8 DoD challenge mock 3패턴.

v0.1 최소 게이트 한정: status(403/429) + 본문 시그니처로 차단 감지,
차단이면 렌더링 판정을 VERIFICATION_GATE로 보류하는지 확인.
본격 시그니처 분류(제공자 식별·Unknown Mitigation AND)는 v0.2+ 범위라 여기선 안 봄.
"""

import sys

sys.path.insert(0, "..")
from detection import detect_gate
from rendering import detect_frameworks, judge_rendering_v01
from schemas import HttpProbe, RenderMode

passed = failed = 0


def assert_eq(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}: got={got!r} want={want!r}")


def make_http(status, size, title=None, ctype="text/html"):
    return HttpProbe(
        final_url="https://example.com/",
        status_code=status,
        redirect_chain=["https://example.com/"],
        content_type=ctype,
        encoding="utf-8",
        content_length=size,
        response_headers={},
        title=title,
        meta_description=None,
        elapsed_ms=100,
    )


# ── 명세 §8 challenge mock (a) Cloudflare형: 403 + "Just a moment" ──
print("\n=== (a) Cloudflare형 — 403 + 'Just a moment' ===")
cf_html = "<html><head><title>Just a moment...</title></head><body>checking your browser. ray id: 8a1b</body></html>"
cf_http = make_http(403, len(cf_html), title="Just a moment...")
blk = detect_gate(cf_http, cf_html, cf_http.title)
assert_eq("Cloudflare 차단 감지", blk.access_restricted, True)
j = judge_rendering_v01(cf_html, cf_http, detect_frameworks(cf_html))
assert_eq("Cloudflare → VERIFICATION_GATE", j.value, RenderMode.VERIFICATION_GATE.value)
print(f"      사유: {blk.reason}")

# ── 명세 §8 challenge mock (b) Vercel형: 200 + "Security Checkpoint" 본문 ──
# 핵심: status는 정상(200)이라 status만 보면 못 잡고 *본문 시그니처*로 잡아야 함.
print("\n=== (b) Vercel형 — 200 + 'Security Checkpoint' 본문 (헤더 단서 약함) ===")
vc_html = "<html><head><title>Vercel Security Checkpoint</title></head><body>" + ("x" * 31000) + "</body></html>"
vc_http = make_http(200, len(vc_html), title="Vercel Security Checkpoint")
blk = detect_gate(vc_http, vc_html, vc_http.title)
assert_eq("Vercel 차단 감지 (200이지만 본문 시그니처)", blk.access_restricted, True)
j = judge_rendering_v01(vc_html, vc_http, detect_frameworks(vc_html))
assert_eq("Vercel → VERIFICATION_GATE (static_html 오판 아님)", j.value, RenderMode.VERIFICATION_GATE.value)
print(f"      사유: {blk.reason}")

# ── 명세 §8 challenge mock (c) Unknown형: 429 + 지연 (시그니처 없음) ──
# v0.1은 status 429만으로도 차단으로 본다(보수적). Unknown Mitigation AND 조건은 v0.2.
print("\n=== (c) Unknown형 — 429 (본문 시그니처 없음) ===")
uk_html = "<html><body><p>too many requests</p></body></html>"
uk_http = make_http(429, len(uk_html))
blk = detect_gate(uk_http, uk_html, uk_http.title)
assert_eq("429 차단 감지", blk.access_restricted, True)
j = judge_rendering_v01(uk_html, uk_http, detect_frameworks(uk_html))
assert_eq("429 → VERIFICATION_GATE", j.value, RenderMode.VERIFICATION_GATE.value)
print(f"      사유: {blk.reason}")

# ── 음성 케이스: 정상 200 페이지는 차단으로 잡으면 안 됨 (거짓양성 방지) ──
print("\n=== 정상 페이지 — 차단 오탐 없어야 함 ===")
ok_html = "<html><head><title>Welcome</title></head><body>" + ("<p>real content</p>" * 20) + "</body></html>"
ok_http = make_http(200, len(ok_html), title="Welcome")
blk = detect_gate(ok_http, ok_html, ok_http.title)
assert_eq("정상 페이지 → 차단 아님", blk.access_restricted, False)
j = judge_rendering_v01(ok_html, ok_http, detect_frameworks(ok_html))
assert_eq("정상 페이지 → STATIC_HTML (차단 게이트 통과)", j.value, RenderMode.STATIC_HTML.value)

# ── 경계 케이스: 정상 단어 'checkpoint'가 본문에 우연히 있어도 'security checkpoint' 아니면 통과 ──
print("\n=== 경계 — 'checkpoint' 단어 단독은 오탐 아님 ===")
edge_html = "<html><body>" + ("<p>git checkpoint commit</p>" * 10) + "</body></html>"
edge_http = make_http(200, len(edge_html), title="Git Guide")
blk = detect_gate(edge_http, edge_html, edge_http.title)
assert_eq("'checkpoint' 단독 → 차단 아님", blk.access_restricted, False)

print(f"\n{'=' * 60}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
