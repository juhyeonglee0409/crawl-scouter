"""Professional CLI text report regression tests."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from report_text import format_report
from schemas import (
    STRONG,
    Evidence,
    GateStatus,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
    SitemapCandidate,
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


phase2 = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=False,
    error="2단계 실패 - 1단계 결과만으로 판단하세요",
    status_code=429,
    rendered_title="Vercel Security Checkpoint",
    gate_status=GateStatus.RESTRICTED.value,
)

report = ScoutReport(
    url="https://blocked.example/products",
    timestamp="2026-06-04 03:00:00",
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
        raw_size=100,
        error="robots 429 → rate limit/challenge 가능성",
    ),
    http=HttpProbe(
        final_url="https://blocked.example/products",
        status_code=429,
        redirect_chain=["https://blocked.example/products"],
        content_type="text/html",
        encoding="utf-8",
        content_length=33809,
        response_headers={"x-vercel-mitigated": "challenge"},
        title="Vercel Security Checkpoint",
        meta_description=None,
        elapsed_ms=2045,
    ),
    frameworks=[],
    rendering_judgment=Judgment(
        RenderMode.VERIFICATION_GATE.value,
        1.0,
        [
            Evidence("anti-bot 제공자 Vercel 식별 (header:x-vercel-mitigated) [강도 0.4]", STRONG),
            Evidence("§3.3 verification mock 테스트셋", STRONG),
        ],
    ),
    sitemap_candidates=[
        SitemapCandidate(
            "https://blocked.example/sitemap.xml",
            "common_path",
            200,
            "text/html",
            False,
            "Content-Type text/html → HTML catch-all 가능성",
        )
    ],
    extra_signals={
        "block_detail": {
            "provider": "Vercel",
            "provider_signals": ["header:x-vercel-mitigated"],
        },
        "phase2": phase2,
        "data_summary": {
            "winner": "products",
            "array_length": 20,
            "sample_keys": "'id', 'name', 'price'",
        },
    },
)

text = format_report(report)

print("\n=== Professional text report ===")
for expected in [
    "━━ Crawl Scout Report",
    "─ Access",
    "─ Browser attempt",
    "─ Rendering",
    "─ Robots",
    "─ Data signals",
    "─ Recommendation",
    "Best path:",
    "Next steps:",
]:
    check(f"contains {expected}", expected in text)

for forbidden in [
    "======",
    "§3.3",
    "[강도",
    "v0.3",
    "v0.4",
    "[이후 버전에서]",
    "verification mock 테스트셋",
    "header:x-vercel-mitigated",
    "2단계 실패",
    "1단계 결과",
    "Phase 2",
    "anti-bot",
    "challenge",
]:
    check(f"omits internal term {forbidden}", forbidden not in text, text)

check("provider name remains", "Provider:  Vercel" in text)
check("robots 429 is unavailable", "unavailable — HTTP 429 (rate limit/verification)" in text)
check("sitemap rejection reason remains useful", "HTML catch-all 가능성" in text)

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
