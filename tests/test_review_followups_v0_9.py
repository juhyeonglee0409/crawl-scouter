"""Regression tests for v0.9 review follow-ups.

All fixtures are synthetic. Do not add real target domains, cookie values,
or captured browser headers to this file.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api_candidates import verify_api_candidates_head
from profile_io import load_profile
from profile_phase2 import _safe_slug
from protocol_builder import build_execution_protocol
from rsc_payloads import extract_rsc_payload_candidates
from schemas import (
    Evidence,
    HttpProbe,
    Judgment,
    ProfilePhase2Result,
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


def base_report(extra_signals=None, judgment=None):
    return ScoutReport(
        url="https://target.example/dashboard",
        timestamp="2026-06-11 00:00:00",
        diagnostic_version="0.9.0",
        diagnostic_ua="CharlesSmith/0.9.0",
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used="utf-8",
            parse_success=True,
            allowed_for_ua=True,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
            error=None,
        ),
        http=HttpProbe(
            final_url="https://target.example/challenge-result?token=synthetic",
            status_code=429,
            redirect_chain=["https://target.example/challenge-result?token=synthetic"],
            content_type="text/html",
            encoding="utf-8",
            content_length=1234,
            response_headers={},
            title="Example Verification",
            meta_description="Synthetic dashboard",
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=judgment
        or Judgment(
            RenderMode.VERIFICATION_GATE.value,
            1.0,
            [Evidence("Example verification boundary", 0.4, "required")],
        ),
        sitemap_candidates=[],
        extra_signals=extra_signals or {},
    )


print("\n=== 1) profile-cleared fallback path without RSC ===")
phase2 = ProfilePhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    transport="curl_cffi",
    profile_used=True,
    ok=True,
    checkpoint_cleared=True,
    status_code=200,
    rendered_url="https://target.example/dashboard",
    rendered_html_length=2048,
    rendered_title="Example Metrics Dashboard",
    rendered_content_type="text/html",
    gate_status="profile_cleared",
    rendered_judgment=Judgment(
        RenderMode.SSR_FULL.value,
        0.9,
        [Evidence("winner='inline.payload' length 2", 0.7, "json")],
    ),
)
report = base_report(extra_signals={"phase2_profile": phase2, "gate_status": "profile_cleared"})
protocol = build_execution_protocol(report)
check("profile-cleared report without RSC does not fall to manual_review", protocol.best_path == "requests")
check("profile-cleared risk is low", protocol.pre_check.risk_level == "low")


print("\n=== 2) budget_exceeded risk is restricted ===")
budget_report = base_report(extra_signals={"gate_status": "budget_exceeded"})
budget_protocol = build_execution_protocol(budget_report)
check("budget_exceeded is restricted", budget_protocol.pre_check.risk_level == "restricted")


print("\n=== 3) raw filename strips query and fragment ===")
slug = _safe_slug("https://target.example/dashboard?token=example-secret#frag")
check("slug does not contain query secret", "example-secret" not in slug and "token" not in slug and "frag" not in slug, slug)
check("slug keeps safe host/path hint", slug.startswith("target.example_dashboard_"), slug)


print("\n=== 4) public JSON preserves URL identifiers ===")
payload = report_to_json(base_report())
payload_text = json.dumps(payload, ensure_ascii=False)
check("URL still contains literal path segment", "challenge-result" in payload["http"]["final_url"], payload["http"]["final_url"])
check("URL was not public-term rewritten", "verification-result?token=synthetic" not in payload_text)


print("\n=== 5) RSC script regex accepts attributes and semicolon ===")
rows = [{"type": "alpha", "liveViews": 3, "liveChannels": 1, "chatCount": 2, "createdAt": "2026-06-11"}]
rsc_text = '0:["$","main",null,{"payload":' + json.dumps(rows, separators=(",", ":")) + "}]"
rsc_html = '<html><script nonce="abc"> self.__next_f.push(' + json.dumps([1, rsc_text]) + "); </script></html>"
candidates = extract_rsc_payload_candidates(rsc_html)
check("RSC parser handles attributed script", len(candidates) == 1)


print("\n=== 6) +json content types confirm API candidates ===")


class Candidate:
    def __init__(self, url, grade="A"):
        self.url = url
        self.grade = grade
        self.usable_for_collection = True


class Response:
    status_code = 200
    headers = {"content-type": "application/vnd.api+json; charset=utf-8"}


class Fetcher:
    def head(self, url):
        self.url = url
        return Response()


api_result = verify_api_candidates_head(Fetcher(), "https://target.example", [Candidate("/api/data")])[0]
check("+json API candidate is confirmed", api_result.verification == "confirmed")


print("\n=== 7) invalid profile transport is rejected early ===")
tmp_profile = Path(__file__).with_name("_tmp_bad_transport_profile.json")
tmp_profile.write_text(json.dumps({"transport": "bogus", "cookies": {"_gate": "example-cookie"}}), encoding="utf-8")
try:
    try:
        load_profile(str(tmp_profile))
        rejected = False
    except ValueError as exc:
        rejected = "profile transport" in str(exc)
finally:
    tmp_profile.unlink(missing_ok=True)
check("invalid profile transport raises ValueError", rejected)


if failed:
    print(f"\nFAILED: {failed}, PASSED: {passed}")
    raise SystemExit(1)
print(f"\nOK: {passed} checks passed")
