"""v0.6b public output terminology.

Removed aliases stay absent from TXT/HTML/JSON output.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from report_html import format_html_report
from report_text import format_report
from schemas import (
    STRONG,
    Evidence,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
)
from scouter import report_to_json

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


def no_old_terms(blob: str) -> bool:
    old_terms = [
        "blocked_challenge",
        "BLOCKED_CHALLENGE",
        "BlockSignal",
        "detect_block",
        "anti-bot",
        "Anti-bot",
        "challenge",
        "Challenge",
        "CHALLENGE",
        "Preflight",
        "preflight",
    ]
    return not any(term in blob for term in old_terms)


phase2 = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=False,
    error="Playwright로도 미통과. verification title 유지, detect_gate 결과 유지.",
    status_code=429,
    rendered_url="https://example.com/",
    rendered_html_length=1000,
    rendered_title="Vercel Security Checkpoint",
    challenge_passed=False,
    challenge_reason="verification_gate from GateSignal; access control evidence",
)

report = ScoutReport(
    url="https://example.com/",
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
        raw_size=1000,
        error="robots 429 → rate limit/verification 가능성",
    ),
    http=HttpProbe(
        final_url="https://example.com/",
        status_code=429,
        redirect_chain=["https://example.com/"],
        content_type="text/html",
        encoding="utf-8",
        content_length=1000,
        response_headers={},
        title="Vercel Security Checkpoint",
        meta_description=None,
        elapsed_ms=10,
    ),
    frameworks=[],
    rendering_judgment=Judgment(
        RenderMode.VERIFICATION_GATE.value,
        1.0,
        [
            Evidence("access control 제공자 Vercel 식별", STRONG, "required"),
            Evidence("본문에 verification 시그니처 발견", STRONG, "required"),
            Evidence("GateSignal/detect_gate evidence", STRONG, "required"),
        ],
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

text_report = format_report(report)
html_report = format_html_report(report)
json_report = report_to_json(report)
json_blob = json.dumps(json_report, ensure_ascii=False, sort_keys=True)


print("\n=== 1) old public terms absent ===")
check("TXT output has no old terms", no_old_terms(text_report), text_report)
check("HTML output has no old terms", no_old_terms(html_report), html_report)
check("JSON output has no old terms", no_old_terms(json_blob), json_blob)


print("\n=== 2) new public terms present ===")
check("TXT uses verification wording", "Verification gate" in text_report and "Gate:" in text_report)
check("HTML uses verification", "verification" in html_report and "access control" in html_report)
check("TXT title uses Scout", "Crawl Scout Report" in text_report)
check("HTML title uses Scout", "Crawl Scout Report" in html_report and "Crawl Scout HTML Report" in html_report)
check(
    "JSON rendering value converted",
    json_report["rendering_judgment"]["value"] == "verification_gate",
    json_report["rendering_judgment"]["value"],
)
check(
    "JSON phase2 trigger converted",
    json_report["phase2"]["trigger"] == "verification_gate",
    json_report["phase2"]["trigger"],
)
check(
    "JSON phase2 keys renamed",
    "verification_passed" in json_report["phase2"]
    and "verification_reason" in json_report["phase2"]
    and "challenge_passed" not in json_report["phase2"]
    and "challenge_reason" not in json_report["phase2"],
    json_report["phase2"].keys(),
)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
