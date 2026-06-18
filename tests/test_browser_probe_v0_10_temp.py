"""Regression tests for bounded browser_probe protocol exposure."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from browser_probe import _sanitize_url, _screenshot_save_reason, _write_raw_html
from profile_io import BrowserProfile
from profile_phase2 import _write_profile_raw_html
from protocol_builder import build_execution_protocol
from scouter import report_to_json
from schemas import (
    DEFAULT_UA,
    STRONG,
    VERSION,
    BestPath,
    Evidence,
    GateStatus,
    HttpProbe,
    Judgment,
    ProfileSummary,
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


def base_report(browser_probe):
    return ScoutReport(
        url="https://target.example/",
        timestamp="2026-06-11 00:00:00",
        diagnostic_version=VERSION,
        diagnostic_ua=DEFAULT_UA,
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=429,
            encoding_used="utf-8",
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=0,
            error="robots 429",
        ),
        http=HttpProbe(
            final_url="https://target.example/",
            status_code=429,
            redirect_chain=[],
            content_type="text/html",
            encoding="utf-8",
            content_length=1024,
            response_headers={},
            title="Security Checkpoint",
            meta_description=None,
            elapsed_ms=100,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            RenderMode.VERIFICATION_GATE.value,
            1.0,
            [Evidence("verification gate", STRONG, "required")],
        ),
        sitemap_candidates=[],
        extra_signals={
            "gate_status": GateStatus.RESTRICTED.value,
            "boundary_signals": [
                {
                    "source": "http",
                    "signal": "http_429",
                    "severity": "grey",
                    "action": "recorded",
                    "detail": "mock",
                    "target": "https://target.example/",
                }
            ],
            "browser_probe": browser_probe,
        },
    )


probe = {
    "attempted": True,
    "ok": True,
    "target_url": "https://target.example/",
    "rendered_url": "https://target.example/",
    "status_code": 429,
    "title": "Security Checkpoint",
    "html_length": 12345,
    "screenshot_artifact": "artifacts/browser_probe/target.browser_probe.png",
    "raw_artifact": "artifacts/browser_probe/target.browser_probe.html",
    "browser_probe_artifacts_allowed": True,
    "browser_probe_screenshot_saved": True,
    "browser_probe_screenshot_save_reason": "saved",
    "browser_probe_raw_saved": True,
    "browser_probe_raw_save_reason": "saved",
    "visible_text_sample": "Security checkpoint. Please wait.",
    "candidate_links": [{"text": "Ranking", "href": "https://target.example/ranking"}],
    "candidate_forms": [{"method": "GET", "action": "", "inputs": [{"name": "q", "type": "text"}]}],
    "candidate_buttons": [{"text": "Continue", "type": "button"}],
    "checkpoint_detected": True,
    "captcha_detected": False,
    "login_required_likely": False,
    "rate_limited": True,
    "visible_content_likely": False,
    "url_resolution_needed": True,
    "url_candidates": [{"text": "Ranking", "href": "https://target.example/ranking"}],
    "profile_or_session_likely_needed": True,
    "elapsed_ms": 900,
    "error": None,
}

report = base_report(probe)
protocol = build_execution_protocol(report)
report.protocol = protocol
payload = report_to_json(report)

check("manual_review retained", protocol.best_path == BestPath.MANUAL_REVIEW.value)
check("browser_probe exposed on protocol", protocol.browser_probe == probe)
check("browser_probe exposed on report JSON", payload["browser_probe"]["rate_limited"] is True)
check("browser_probe exposed on protocol JSON", payload["protocol"]["browser_probe"]["checkpoint_detected"] is True)
check("browser probe raw save status exposed", payload["browser_probe"]["browser_probe_raw_saved"] is True)
check("browser probe screenshot save status exposed", payload["browser_probe"]["browser_probe_screenshot_saved"] is True)
check(
    "browser probe URL redaction removes query secrets",
    _sanitize_url("https://example.test/ranking?session=abc&page=1&csrf=token")
    == "https://example.test/ranking?session=REDACTED&page=VALUE&csrf=REDACTED",
)
check("url resolution follows browser_probe", protocol.url_resolution_needed is True)
check("profile/session follows browser_probe", protocol.profile_or_session_likely_needed is True)
check(
    "recovery plan includes browser probe review",
    any(item.get("action") == "review_browser_probe" for item in protocol.recovery_plan),
    protocol.recovery_plan,
)
check("Arthur inspect remains blocked", protocol.arthur_inspect_recommended is False)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    screenshot_reason = _screenshot_save_reason(root, profile_or_session_used=True)
    raw_path, raw_saved, raw_reason = _write_raw_html(
        "<html><input type='hidden' name='csrf' value='secret'></html>",
        root,
        "https://example.test/?session=secret",
        save_raw_html=True,
        profile_or_session_used=True,
    )
    check(
        "browser probe does not save raw HTML under profile/session context",
        raw_path is None
        and raw_saved is False
        and raw_reason == "disabled_profile_or_session_context"
        and screenshot_reason == "disabled_profile_or_session_context"
        and not list(root.rglob("*.html")),
        (raw_path, raw_saved, raw_reason, screenshot_reason, list(root.rglob("*.html"))),
    )

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    raw_path, raw_saved, raw_reason = _write_raw_html(
        "<html><main>public checkpoint page</main></html>",
        root,
        "https://example.test/ranking",
        save_raw_html=True,
        profile_or_session_used=False,
    )
    check(
        "browser probe saves raw HTML only when policy allows",
        raw_path is not None and raw_path.exists() and raw_saved is True and raw_reason == "saved",
        (raw_path, raw_saved, raw_reason),
    )

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    profile = BrowserProfile(summary=ProfileSummary(provided=True, cookie_names=["session_id"]))
    raw_artifact, raw_saved, raw_reason = _write_profile_raw_html(
        "<html><main>account scoped page</main></html>",
        root,
        "https://example.test/account",
        profile=profile,
    )
    check(
        "profile phase2 does not save raw HTML under profile/session context",
        raw_artifact is None
        and raw_saved is False
        and raw_reason == "disabled_profile_or_session_context"
        and not list(root.rglob("*.html")),
        (raw_artifact, raw_saved, raw_reason, list(root.rglob("*.html"))),
    )

print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
