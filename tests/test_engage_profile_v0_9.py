"""v0.9 Engage profile and RSC payload tests.

All fixtures are synthetic. Do not add real target domains, cookie values,
or captured browser headers to this file.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from profile_io import load_profile
from profile_phase2 import should_run_profile_phase2
from protocol_builder import build_execution_protocol
from rsc_payloads import extract_rsc_payload_candidates
from schemas import (
    BoundarySignal,
    Evidence,
    HttpProbe,
    Judgment,
    ProfilePhase2Result,
    ProfileSummary,
    RenderMode,
    RobotsResult,
    RscPayloadCandidate,
    ScoutReport,
)
from scouter import _collision_safe_output_path, report_to_json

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


def base_report(extra_signals=None, status=429, title="Example Security Checkpoint"):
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
            final_url="https://target.example/dashboard",
            status_code=status,
            redirect_chain=[],
            content_type="text/html",
            encoding="utf-8",
            content_length=1234,
            response_headers={},
            title=title,
            meta_description="Synthetic dashboard",
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            RenderMode.VERIFICATION_GATE.value,
            1.0,
            [Evidence("Example verification boundary", 0.4, "required")],
        ),
        sitemap_candidates=[],
        extra_signals=extra_signals or {},
    )


def synthetic_rsc_html():
    rows = [
        {"type": "alpha", "createdAt": "2026-06-11T00:00:00Z", "liveViews": 120, "liveChannels": 3, "chatCount": 11},
        {"type": "beta", "createdAt": "2026-06-11T00:05:00Z", "liveViews": 80, "liveChannels": 2, "chatCount": 4},
    ]
    text = '0:["$","main",null,{"payload":' + json.dumps(rows, separators=(",", ":")) + "}]"
    return "<html><script>self.__next_f.push(" + json.dumps([1, text]) + ")</script></html>"


print("\n=== 1) RSC extraction ===")
candidates = extract_rsc_payload_candidates(synthetic_rsc_html())
check("extracts one synthetic RSC payload", len(candidates) == 1, candidates)
check("classifies platform timeseries", candidates[0].classification == "platform_timeseries")
check("counts rows", candidates[0].rows == 2)
check("captures keys", {"type", "createdAt", "liveViews"}.issubset(set(candidates[0].keys)))


print("\n=== 2) profile secrets are summarized, not logged ===")
tmp_profile = Path(__file__).with_name("_tmp_profile_v0_9.json")
secret_value = "example-token-do-not-log"
tmp_profile.write_text(
    json.dumps(
        {
            "type": "browser",
            "transport": "curl_cffi",
            "user_agent": "Mozilla/5.0 Example Browser",
            "headers": {"Authorization": secret_value, "X-Trace": "synthetic"},
            "cookies": {"_gate": "example-cookie", "session_csrf": secret_value},
        }
    ),
    encoding="utf-8",
)
try:
    profile = load_profile(str(tmp_profile))
finally:
    tmp_profile.unlink(missing_ok=True)

summary_json = json.dumps(profile.summary.to_dict(), ensure_ascii=False)
check("summary marks profile provided", profile.summary.provided is True)
check("summary marks secret logging false", profile.summary.secret_values_logged is False)
check("summary contains cookie names", "_gate" in summary_json and "session_csrf" in summary_json)
check("summary does not contain cookie/header values", secret_value not in summary_json and "example-cookie" not in summary_json)


print("\n=== 3) protocol selects RSC after profile Phase 2 clears boundary ===")
rsc_candidate = RscPayloadCandidate(
    index=0,
    rows=2,
    keys=["platform", "liveViews", "liveChannels", "chatCount"],
    types=["dict"],
    classification="platform_timeseries",
)
profile_summary = ProfileSummary(
    provided=True,
    type="browser",
    status="accepted",
    transport="curl_cffi",
    header_names=["User-Agent", "Authorization:redacted"],
    cookie_names=["_gate", "session_csrf"],
    user_agent_provided=True,
    secret_values_logged=False,
)
phase2 = ProfilePhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    transport="curl_cffi",
    profile_used=True,
    ok=True,
    checkpoint_cleared=True,
    status_code=200,
    rendered_url="https://target.example/dashboard",
    rendered_html_length=4096,
    rendered_title="Example Metrics Dashboard",
    rendered_content_type="text/html",
    gate_status="profile_cleared",
    rsc_push_count=1,
    rsc_payload_candidates=[rsc_candidate],
)
report = base_report(
    extra_signals={
        "boundary_signals": [
            BoundarySignal("http", "http_429", "grey", "recorded", "Phase 1 boundary", "https://target.example")
        ],
        "profile_summary": profile_summary,
        "phase2_profile": phase2,
        "rsc_payload_candidates": [rsc_candidate],
        "gate_status": "profile_cleared",
    }
)
protocol = build_execution_protocol(report)
report.protocol = protocol
payload = report_to_json(report)
payload_text = json.dumps(payload, ensure_ascii=False)

check("best path is rsc_payload", protocol.best_path == "rsc_payload")
check("collection source is next_rsc_payload", protocol.collection_plan.source == "next_rsc_payload")
check("transport is curl_cffi", protocol.transport == "curl_cffi")
check("profile required is recorded", protocol.profile_required is True)
check("json report records checkpoint cleared", payload["phase2_profile"]["checkpoint_cleared"] is True)
check("json report does not include synthetic secret values", secret_value not in payload_text and "example-cookie" not in payload_text)


print("\n=== 4) transport and output collision policy ===")
check("playwright transport does not enter profile fetcher", should_run_profile_phase2("playwright", profile, True) is False)
tmp_out = Path(__file__).with_name("_tmp_report_v0_9.json")
tmp_out.write_text("existing", encoding="utf-8")
try:
    suffixed = _collision_safe_output_path(tmp_out, explicit=False, force=False)
    check("auto output collision gets suffix", suffixed != tmp_out and suffixed.name.startswith("_tmp_report_v0_9_"))
    try:
        _collision_safe_output_path(tmp_out, explicit=True, force=False)
        explicit_failed = False
    except FileExistsError:
        explicit_failed = True
    check("explicit output collision fails without force", explicit_failed)
    check("explicit output with force keeps path", _collision_safe_output_path(tmp_out, explicit=True, force=True) == tmp_out)
finally:
    tmp_out.unlink(missing_ok=True)


if failed:
    print(f"\nFAILED: {failed}, PASSED: {passed}")
    raise SystemExit(1)
print(f"\nOK: {passed} checks passed")
