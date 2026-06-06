"""v0.6 Verification Gate Phase 2 확정 기준."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright_phase2 import (
    _phase2_failure,
    judge_challenge_phase2_pass,
    phase2_wait_plan,
    should_run_playwright_phase2,
    valid_gate_api_evidence,
)
from report_html import format_html_report
from schemas import (
    STRONG,
    BrowserApiObservation,
    Evidence,
    GateStatus,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
)

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {name}{suffix}")


def gate_report(phase2):
    return ScoutReport(
        url="https://shop.example.com/products",
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.8.1",
        diagnostic_ua="CharlesSmith/0.8.1",
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=404,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=True,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=0,
        ),
        http=HttpProbe(
            final_url="https://shop.example.com/products",
            status_code=429,
            redirect_chain=["https://shop.example.com/products"],
            content_type="text/html",
            encoding="utf-8",
            content_length=1000,
            response_headers={"x-vercel-mitigated": "challenge"},
            title="Vercel Security Checkpoint",
            meta_description=None,
            elapsed_ms=10,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            RenderMode.VERIFICATION_GATE.value,
            1.0,
            [Evidence("access control 제공자 Vercel 식별", STRONG, "required")],
        ),
        sitemap_candidates=[],
        extra_signals={
            "block_detail": {
                "provider": "Vercel",
                "provider_signals": ["header:x-vercel-mitigated"],
            },
            "phase2": phase2,
        },
    )


phase1_html = "<html><title>Security Checkpoint</title><body>security checkpoint</body></html>"
rich_html = (
    "<html><title>Products</title><body><main>"
    + "".join(f"<article><h2>Product {i}</h2><p>Detailed product description {i}</p></article>" for i in range(12))
    + "</main></body></html>"
)
rendered_judgment = Judgment(
    "SSR_PARTIAL (페이지네이션 추적 필요)",
    1.0,
    [Evidence("데이터 배열 winner='products' (점수 0.9, 길이 12, 샘플 키: ['id', 'name'])", STRONG, "required")],
)


print("\n=== 1) trigger ===")
check("verification_gate 문자열이면 Phase 2 실행", should_run_playwright_phase2(Judgment("verification_gate", 1.0)))


print("\n=== 2) pass/restricted criteria ===")
status, reason = judge_challenge_phase2_pass(
    phase1_html=phase1_html,
    rendered_html=rich_html,
    rendered_title="Products",
    status_code=200,
    rendered_judgment=rendered_judgment,
    target_url="https://shop.example.com/products",
)
check("status 200 + 정상 title + 콘텐츠 증가 → PASSED", status == GateStatus.PASSED, reason)

status, reason = judge_challenge_phase2_pass(
    phase1_html=phase1_html,
    rendered_html=rich_html,
    rendered_title="Security Checkpoint",
    status_code=200,
    rendered_judgment=rendered_judgment,
    target_url="https://shop.example.com/products",
)
check("status 200이어도 gate title 유지 → RESTRICTED", status == GateStatus.RESTRICTED, reason)

status, reason = judge_challenge_phase2_pass(
    phase1_html=phase1_html,
    rendered_html=rich_html,
    rendered_title="Products",
    status_code=403,
    rendered_judgment=rendered_judgment,
    target_url="https://shop.example.com/products",
)
check("status 403 유지 → RESTRICTED", status == GateStatus.RESTRICTED, reason)


print("\n=== 3) failure statuses ===")
not_attempted = _phase2_failure(
    RenderMode.VERIFICATION_GATE.value,
    "Playwright 사용 불가",
    challenge_passed=False,
    gate_status=GateStatus.NOT_ATTEMPTED,
    attempted=False,
)
check(
    "Playwright 미설치 → NOT_ATTEMPTED",
    not_attempted.gate_status == GateStatus.NOT_ATTEMPTED.value and not_attempted.attempted is False,
)

phase2_error = _phase2_failure(
    RenderMode.VERIFICATION_GATE.value,
    "Playwright 타임아웃",
    challenge_passed=False,
    gate_status=GateStatus.PHASE2_ERROR,
)
check("브라우저 타임아웃 → PHASE2_ERROR", phase2_error.gate_status == GateStatus.PHASE2_ERROR.value)


print("\n=== 4) Best Path after pass ===")
phase2_api = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=True,
    status_code=200,
    rendered_url="https://shop.example.com/products",
    rendered_html_length=5000,
    rendered_title="Products",
    rendered_judgment=rendered_judgment,
    observed_apis=[
        BrowserApiObservation(
            "https://shop.example.com/api/products",
            "GET",
            "fetch",
            200,
            "application/json",
        )
    ],
    challenge_passed=True,
    gate_status=GateStatus.PASSED.value,
)
api_html = format_html_report(gate_report(phase2_api))
check("통과 후 유효 API 있음 → Best Path api_direct", "권장 방식</span><strong>api_direct</strong>" in api_html)

phase2_dom = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=True,
    status_code=200,
    rendered_url="https://shop.example.com/products",
    rendered_html_length=5000,
    rendered_title="Products",
    rendered_judgment=rendered_judgment,
    observed_apis=[],
    challenge_passed=True,
    gate_status=GateStatus.PASSED.value,
)
dom_html = format_html_report(gate_report(phase2_dom))
check("통과 후 DOM만 → Best Path playwright", "권장 방식</span><strong>playwright</strong>" in dom_html)


print("\n=== 5) valid API evidence ===")
apis = [
    BrowserApiObservation("https://shop.example.com/api/products", "GET", "fetch", 200, "application/json"),
    BrowserApiObservation("https://analytics.example.net/collect", "GET", "fetch", 200, "application/json"),
    BrowserApiObservation("https://shop.example.com/api/html", "GET", "fetch", 200, "text/html"),
    BrowserApiObservation("https://shop.example.com/api/fail", "GET", "fetch", 500, "application/json"),
]
valid = valid_gate_api_evidence(apis, "https://shop.example.com/products")
check(
    "same-origin + JSON + 2xx만 유효 API evidence",
    len(valid) == 1 and valid[0].url.endswith("/api/products"),
    [api.to_dict() for api in valid],
)


print("\n=== 6) wait plan ===")
csr_wait = phase2_wait_plan(RenderMode.CSR.value, settle_ms=250, challenge_extra_wait_ms=3000)
gate_wait = phase2_wait_plan("verification_gate", settle_ms=250, challenge_extra_wait_ms=3000)
check("일반 CSR은 추가 3000ms 없음", csr_wait == (250, 0), csr_wait)
check("verification_gate는 추가 3000ms 적용", gate_wait == (250, 3000), gate_wait)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
