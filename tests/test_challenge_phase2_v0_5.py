"""v0.5 challenge → Phase 2 자동 확장 검증."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright_phase2 import (
    judge_challenge_phase2_pass,
    should_run_playwright_phase2,
)
from report_html import format_html_report
from report_text import format_report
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


def blocked_report(phase2):
    challenge_html_len = 33817
    return ScoutReport(
        url="https://blocked.example/",
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.8.1",
        diagnostic_ua="CharlesSmith/0.8.1",
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=429,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=challenge_html_len,
            error="robots 429 → rate limit/challenge 가능성, 정책 확인 보류",
        ),
        http=HttpProbe(
            final_url="https://blocked.example/",
            status_code=429,
            redirect_chain=["https://blocked.example/"],
            content_type="text/html; charset=utf-8",
            encoding="utf-8",
            content_length=challenge_html_len,
            response_headers={"x-vercel-mitigated": "challenge"},
            title="Vercel Security Checkpoint",
            meta_description=None,
            elapsed_ms=1000,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            RenderMode.VERIFICATION_GATE.value,
            1.0,
            [
                Evidence("anti-bot 제공자 Vercel 식별", STRONG, "required"),
                Evidence("차단 status HTTP 429", STRONG, "required"),
            ],
        ),
        sitemap_candidates=[],
        extra_signals={
            "block_detail": {
                "provider": "Vercel",
                "is_unknown_mitigation": False,
                "provider_signals": ["header:x-vercel-mitigated"],
            },
            "phase2": phase2,
        },
    )


rendered_judgment = Judgment(
    "SSR_PARTIAL (페이지네이션 추적 필요)",
    1.0,
    [
        Evidence("데이터 배열 winner='products' (점수 0.91, 길이 20, 샘플 키: ['id', 'name'])", STRONG, "required"),
        Evidence("일부만 받음 — 받은 배열(20) < 전체(500) → 일부만", STRONG, "bonus"),
    ],
)


print("\n=== 1) verification_gate 트리거 ===")
check(
    "verification_gate이면 Phase 2 실행",
    should_run_playwright_phase2(Judgment(RenderMode.VERIFICATION_GATE.value, 1.0)),
)


print("\n=== 2) challenge 통과/미통과 판정 helper ===")
phase1_html = "<html><title>Security Checkpoint</title><body>security checkpoint</body></html>"
rendered_html = (
    "<html><title>Products</title><body>"
    "<main>"
    + "".join(f"<article>Product {i} detailed description for verification pass.</article>" for i in range(10))
    + "</main>"
    "</body></html>"
)
pass_status, pass_reason = judge_challenge_phase2_pass(
    phase1_html=phase1_html,
    rendered_html=rendered_html,
    rendered_title="Products",
    status_code=200,
    rendered_judgment=rendered_judgment,
)
check(
    "challenge 통과 mock 판정", pass_status == GateStatus.PASSED and "verification 통과됨" in pass_reason, pass_reason
)

fail_status, fail_reason = judge_challenge_phase2_pass(
    phase1_html=phase1_html,
    rendered_html=phase1_html,
    rendered_title="Security Checkpoint",
    status_code=429,
    rendered_judgment=Judgment(RenderMode.VERIFICATION_GATE.value, 1.0),
)
check(
    "challenge 미통과 mock 판정",
    fail_status == GateStatus.RESTRICTED and "Playwright로도 미통과" in fail_reason,
    fail_reason,
)


print("\n=== 3) challenge 통과 후 API direct ===")
phase2_api = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=True,
    status_code=200,
    rendered_url="https://blocked.example/products",
    rendered_html_length=50000,
    rendered_title="Products",
    rendered_judgment=rendered_judgment,
    observed_apis=[
        BrowserApiObservation(
            url="https://blocked.example/api/v2/products",
            method="GET",
            resource_type="fetch",
            status=200,
            content_type="application/json",
        )
    ],
    challenge_passed=True,
    challenge_reason="challenge 통과됨 (브라우저 자동 해소)",
    gate_status=GateStatus.PASSED.value,
)
api_html = format_html_report(blocked_report(phase2_api))
check("challenge 통과 후 Best Path api_direct", "권장 방식</span><strong>api_direct</strong>" in api_html)
check("challenge 통과 상태 HTML 표시", "Vercel JS verification → 브라우저 자동 통과" in api_html)
check("challenge 통과 후 XHR 관찰 API 표시", "https://blocked.example/api/v2/products" in api_html)


print("\n=== 4) challenge 통과 후 DOM-only Playwright ===")
phase2_dom = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=True,
    status_code=200,
    rendered_url="https://blocked.example/products",
    rendered_html_length=50000,
    rendered_title="Products",
    rendered_judgment=rendered_judgment,
    observed_apis=[],
    challenge_passed=True,
    challenge_reason="challenge 통과됨 (브라우저 자동 해소)",
    gate_status=GateStatus.PASSED.value,
)
dom_html = format_html_report(blocked_report(phase2_dom))
check("challenge 통과 DOM-only Best Path playwright", "권장 방식</span><strong>playwright</strong>" in dom_html)


print("\n=== 5) challenge 미통과 manual_review ===")
phase2_failed = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=False,
    error="Playwright로도 미통과. CAPTCHA, 고급 차단, 또는 IP 제한 추정.",
    status_code=429,
    rendered_url="https://blocked.example/",
    rendered_html_length=33817,
    rendered_title="Vercel Security Checkpoint",
    challenge_passed=False,
    challenge_reason="Playwright로도 미통과. CAPTCHA, 고급 차단, 또는 IP 제한 추정.",
    gate_status=GateStatus.RESTRICTED.value,
)
failed_report = blocked_report(phase2_failed)
failed_html = format_html_report(failed_report)
failed_text = format_report(failed_report)
check("challenge 미통과 Best Path manual_review", "권장 방식</span><strong>manual_review</strong>" in failed_html)
check("challenge 미통과 HTML 메시지", "Playwright로도 미통과" in failed_html)
check("challenge 미통과 텍스트 메시지", "not passed (access gate remained)" in failed_text)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
