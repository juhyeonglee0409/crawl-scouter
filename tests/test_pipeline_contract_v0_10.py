"""Charles v0.10.1 pipeline contract tests."""

from __future__ import annotations

import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scouter
from protocol_builder import build_execution_protocol
from schemas import (
    VERSION,
    Evidence,
    HttpProbe,
    Judgment,
    ProfilePhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
)


class FakeFastMCP:
    def __init__(self, name):
        self.name = name

    def tool(self):
        def decorator(func):
            return func

        return decorator

    def run(self):
        return None


mcp_mod = types.ModuleType("mcp")
server_mod = types.ModuleType("mcp.server")
fastmcp_mod = types.ModuleType("mcp.server.fastmcp")
fastmcp_mod.FastMCP = FakeFastMCP
sys.modules.setdefault("mcp", mcp_mod)
sys.modules.setdefault("mcp.server", server_mod)
sys.modules.setdefault("mcp.server.fastmcp", fastmcp_mod)
import scouter_mcp

passed = failed = 0


def check(name: str, cond: bool, detail: object = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {name}{suffix}")


def base_report(*, robots_allowed=True, extra_signals=None, judgment=None):
    return ScoutReport(
        url="https://target.example/dashboard",
        timestamp="2026-06-11 00:00:00",
        diagnostic_version=VERSION,
        diagnostic_ua=f"CharlesSmith/{VERSION}",
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used="utf-8",
            parse_success=True,
            allowed_for_ua=robots_allowed,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
            error=None,
        ),
        http=HttpProbe(
            final_url="https://target.example/dashboard",
            status_code=200,
            redirect_chain=[],
            content_type="text/html",
            encoding="utf-8",
            content_length=2048,
            response_headers={},
            title="Example Dashboard",
            meta_description="Synthetic dashboard",
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=judgment
        or Judgment(
            RenderMode.STATIC_HTML.value,
            0.8,
            [Evidence("Synthetic HTML content", 0.4, "required")],
        ),
        sitemap_candidates=[],
        extra_signals=extra_signals or {},
    )


print("\n=== 1) version and risk ordering ===")
check("VERSION is 0.10.1", VERSION == "0.10.1", VERSION)

profile_phase2 = ProfilePhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    transport="curl_cffi",
    profile_used=True,
    ok=True,
    checkpoint_cleared=True,
    rendered_url="https://target.example/dashboard",
    rendered_html_length=2048,
    rendered_title="Example Dashboard",
    rendered_content_type="text/html",
    gate_status="profile_cleared",
    rendered_judgment=Judgment(RenderMode.STATIC_HTML.value, 0.8),
)
robots_disallowed = base_report(
    robots_allowed=False,
    extra_signals={"phase2_profile": profile_phase2, "gate_status": "profile_cleared"},
)
robots_disallowed_protocol = build_execution_protocol(robots_disallowed)
check(
    "robots disallow overrides profile_cleared risk",
    robots_disallowed_protocol.pre_check.risk_level == "high",
    robots_disallowed_protocol.pre_check.risk_level,
)

profile_cleared = base_report(extra_signals={"phase2_profile": profile_phase2, "gate_status": "profile_cleared"})
profile_cleared_protocol = build_execution_protocol(profile_cleared)
check("profile_cleared alone can be low", profile_cleared_protocol.pre_check.risk_level == "low")


print("\n=== 2) diagnostic_findings contract ===")
api_report = base_report(
    extra_signals={
        "api_grades": [
            {"url": "/api/items.json", "grade": "A", "reason": "synthetic data endpoint"},
            {"url": "/collect", "grade": "C", "reason": "tracking endpoint"},
        ]
    }
)
api_protocol = build_execution_protocol(api_report)
findings = api_protocol.diagnostic_findings
check("diagnostic_findings present", set(findings) == {"api", "sitemap", "rsc"}, findings)
check("api status structured", findings["api"]["status"] in {"selected", "present_not_selected"}, findings["api"])
check("api candidates counted", findings["api"]["candidates_seen"] == 2, findings["api"])
check("sitemap not_found structured", findings["sitemap"]["status"] == "not_found", findings["sitemap"])
check("rsc not_found structured", findings["rsc"]["status"] == "not_found", findings["rsc"])


print("\n=== 3) MCP JSON tools without network ===")
original_scout = scouter.scout
try:
    api_report.protocol = api_protocol
    scouter.scout = lambda url: api_report
    json_report = scouter_mcp.scout_json("https://target.example/dashboard")
    protocol_report = scouter_mcp.scout_protocol("https://target.example/dashboard")
finally:
    scouter.scout = original_scout

rendered = json.dumps({"json": json_report, "protocol": protocol_report}, ensure_ascii=False)
check("scout_json returns dict", isinstance(json_report, dict) and json_report["diagnostic_version"] == VERSION)
check("scout_protocol returns protocol dict", protocol_report.get("diagnostic_findings") == findings)
check("MCP JSON has no synthetic secret", "example-token" not in rendered and "example-cookie" not in rendered)

print(f"\n{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
