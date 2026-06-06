"""v0.8 execution protocol builder tests."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from protocol_builder import build_execution_protocol
from report_html import format_html_report
from schemas import (
    STRONG,
    ApiHeadResult,
    BestPath,
    BrowserApiObservation,
    Evidence,
    GateStatus,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    ProtocolConfig,
    RenderMode,
    RobotsResult,
    ScoutReport,
    SitemapCandidate,
)
from scouter import _attach_protocol, report_to_json, scout
from signals_pro import OfficialPathSignal, PaginationSignal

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


def base_report(**overrides):
    rendering = overrides.pop(
        "rendering",
        Judgment(
            "SSR_FULL (1회 수집으로 충분 추정)",
            0.9,
            [
                Evidence(
                    "데이터 배열 winner='products' (점수 0.9, 길이 20, 샘플 키: ['id', 'name', 'price'])",
                    STRONG,
                    "bonus",
                )
            ],
        ),
    )
    extra = overrides.pop(
        "extra_signals",
        {
            "data_summary": {
                "winner": "products",
                "array_length": 20,
                "sample_keys": "'id', 'name', 'price'",
            },
            "pagination": PaginationSignal(["query_param"], 100, 20, True, False),
            "official_paths": OfficialPathSignal([], False, None, None, False, None),
        },
    )
    robots_allowed = overrides.pop("robots_allowed", True)
    return ScoutReport(
        url=overrides.pop("url", "https://example.com/products"),
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.8.1",
        diagnostic_ua="CharlesSmith/0.8.1",
        delay_used=2.0,
        robots=RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used="utf-8",
            parse_success=True,
            allowed_for_ua=robots_allowed,
            crawl_delay=2.0,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
            error=overrides.pop("robots_error", None),
        ),
        http=HttpProbe(
            final_url=overrides.pop("final_url", "https://example.com/products"),
            status_code=overrides.pop("status", 200),
            redirect_chain=[],
            content_type="text/html",
            encoding="utf-8",
            content_length=1234,
            response_headers={},
            title=overrides.pop("title", "Products"),
            meta_description=overrides.pop("description", "Product catalog"),
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=rendering,
        sitemap_candidates=overrides.pop("sitemap_candidates", []),
        extra_signals=extra,
    )


print("\n=== 1) on/off + Best Path별 기본 ===")
off_report = base_report()
_attach_protocol(off_report, ProtocolConfig(enabled=False))
off_json = report_to_json(off_report)
check(
    "protocol off → ScoutReport.protocol None, JSON 키 없음", off_report.protocol is None and "protocol" not in off_json
)

api_report = base_report(
    extra_signals={
        "data_summary": {"sample_keys": "'id', 'name'", "array_length": 2},
        "api_head": [ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD confirmed")],
        "official_paths": OfficialPathSignal([], False, None, None, False, None),
    }
)
api_protocol = build_execution_protocol(api_report)
check(
    "api_direct → connection_test API URL, source=api",
    api_protocol.best_path == BestPath.API_DIRECT.value
    and api_protocol.connection_test.url.endswith("/api/items")
    and api_protocol.collection_plan.source == "api",
)

requests_protocol = build_execution_protocol(base_report())
check(
    "requests → source=html",
    requests_protocol.best_path == BestPath.REQUESTS.value and requests_protocol.collection_plan.source == "html",
)

sitemap_protocol = build_execution_protocol(
    base_report(
        sitemap_candidates=[SitemapCandidate("https://example.com/sitemap.xml", "robots", 200, "application/xml", True)]
    )
)
check(
    "sitemap_first → source=sitemap",
    sitemap_protocol.best_path == BestPath.SITEMAP_FIRST.value and sitemap_protocol.collection_plan.source == "sitemap",
)

playwright_protocol = build_execution_protocol(
    base_report(
        rendering=Judgment(
            RenderMode.CSR.value, 0.6, [Evidence("초기 HTML 데이터 미발견 - CSR 의심", STRONG, "required")]
        ),
        extra_signals={"official_paths": OfficialPathSignal([], False, None, None, False, None)},
    )
)
check(
    "playwright → source=rendered_dom",
    playwright_protocol.best_path == BestPath.PLAYWRIGHT.value
    and playwright_protocol.collection_plan.source == "rendered_dom",
)

manual_phase2 = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.VERIFICATION_GATE.value,
    ok=False,
    observed_apis=[],
    gate_status=GateStatus.RESTRICTED.value,
)
manual_protocol = build_execution_protocol(
    base_report(
        status=429,
        title="Security Checkpoint",
        rendering=Judgment(
            RenderMode.VERIFICATION_GATE.value, 1.0, [Evidence("verification gate", STRONG, "required")]
        ),
        extra_signals={"phase2": manual_phase2, "gate_status": GateStatus.RESTRICTED.value},
    )
)
check(
    "manual_review → connection_test None, notes 존재",
    manual_protocol.best_path == BestPath.MANUAL_REVIEW.value
    and manual_protocol.connection_test is None
    and manual_protocol.collection_plan is None
    and bool(manual_protocol.notes),
)


print("\n=== 2) 엣지 케이스 ===")
robots_disallow = build_execution_protocol(
    base_report(
        robots_allowed=False,
        robots_error="Disallow matched",
        extra_signals={
            "api_head": [ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD confirmed")],
            "official_paths": OfficialPathSignal([], False, None, None, False, None),
        },
    )
)
check(
    "api_direct + robots disallow → pre_check 경고, 프로토콜 생성",
    robots_disallow.best_path == BestPath.API_DIRECT.value
    and robots_disallow.pre_check.robots_status == "disallowed"
    and robots_disallow.connection_test is not None
    and "robots_warning" in " ".join(robots_disallow.notes),
)

observed = BrowserApiObservation("https://example.com/api/hidden", "GET", "fetch", 200, "application/json")
manual_observed = build_execution_protocol(
    base_report(
        status=429,
        title="Security Checkpoint",
        rendering=Judgment(
            RenderMode.VERIFICATION_GATE.value, 1.0, [Evidence("verification gate", STRONG, "required")]
        ),
        extra_signals={
            "phase2": PlaywrightPhase2Result(
                attempted=True,
                trigger=RenderMode.VERIFICATION_GATE.value,
                ok=False,
                observed_apis=[observed],
                gate_status=GateStatus.RESTRICTED.value,
            ),
            "gate_status": GateStatus.RESTRICTED.value,
        },
    )
)
check(
    "manual_review + 관찰 API → notes에 URL",
    "observed_but_not_verified" in " ".join(manual_observed.notes)
    and "https://example.com/api/hidden" in " ".join(manual_observed.notes),
)

login_protocol = build_execution_protocol(
    base_report(
        title="Login required",
        rendering=Judgment(
            RenderMode.CSR.value, 0.6, [Evidence("초기 HTML 데이터 미발견 - CSR 의심", STRONG, "required")]
        ),
        extra_signals={"official_paths": OfficialPathSignal([], False, None, None, False, None)},
    )
)
check(
    "playwright + login → pre_check.login_required true",
    login_protocol.best_path == BestPath.PLAYWRIGHT.value
    and login_protocol.pre_check.login_required is True
    and "세션" in " ".join(login_protocol.notes),
)

unknown_pagination = build_execution_protocol(
    base_report(
        extra_signals={
            "data_summary": {"sample_keys": "'id', 'name'", "array_length": 10},
            "official_paths": OfficialPathSignal([], False, None, None, False, None),
        }
    )
)
check("pagination unknown → type='unknown'", unknown_pagination.collection_plan.pagination.type == "unknown")

header_protocol = build_execution_protocol(
    base_report(
        extra_signals={
            "api_head": [ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD confirmed")],
            "request_headers": {
                "Authorization": "Bearer secret",
                "Cookie": "sid=secret",
                "X-API-Key": "secret",
                "Accept": "application/json",
            },
            "official_paths": OfficialPathSignal([], False, None, None, False, None),
        }
    )
)
headers_dump = str(header_protocol.connection_test.headers)
check(
    "민감 header 제외",
    "Authorization" not in headers_dump
    and "Cookie" not in headers_dump
    and "X-API-Key" not in headers_dump
    and "Accept" in headers_dump,
)


print("\n=== 3) agent prompt / HTML / JSON / CLI ===")
prompt_off = build_execution_protocol(base_report(), ProtocolConfig(agent_prompt_enabled=False))
check("agent_prompt_enabled=False → agent_prompt None", prompt_off.agent_prompt is None)

prompt_on = build_execution_protocol(base_report(), ProtocolConfig(agent_prompt_enabled=True))
check(
    "agent_prompt_enabled=True → protocol JSON 포함",
    prompt_on.agent_prompt is not None
    and '"best_path"' in prompt_on.agent_prompt
    and '"pre_check"' in prompt_on.agent_prompt,
)
check("agent_prompt 민감 header 하드코딩 금지 규칙 포함", "민감 header 하드코딩 금지" in prompt_on.agent_prompt)

html_report = base_report()
html_report.protocol = prompt_off
html = format_html_report(html_report)
check("HTML 리포트 프로토콜 섹션 표시", 'id="execution-protocol"' in html and "Protocol JSON" in html)

html_off = format_html_report(base_report())
check("HTML 리포트 protocol off → 섹션 없음", 'id="execution-protocol"' not in html_off)

json_report = base_report()
json_report.protocol = prompt_off
json_out = report_to_json(json_report)
check("JSON 직렬화 포함", "protocol" in json_out and json_out["protocol"]["best_path"] == BestPath.REQUESTS.value)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
help_run = subprocess.run(
    [sys.executable, os.path.join(root, "scouter.py"), "--help"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "CLI --protocol, --agent-prompt 플래그",
    help_run.returncode == 0 and "--protocol" in help_run.stdout and "--agent-prompt" in help_run.stdout,
)

try:
    scout("not-a-url", "UA", None, lambda step: None)
    positional_ok = False
except ValueError:
    positional_ok = True
except TypeError:
    positional_ok = False
check("scout() 기존 호출 호환", positional_ok)

check(
    "BestPath enum과 protocol source 일관성",
    {
        api_protocol.best_path: api_protocol.collection_plan.source,
        requests_protocol.best_path: requests_protocol.collection_plan.source,
        sitemap_protocol.best_path: sitemap_protocol.collection_plan.source,
        playwright_protocol.best_path: playwright_protocol.collection_plan.source,
    }
    == {
        BestPath.API_DIRECT.value: "api",
        BestPath.REQUESTS.value: "html",
        BestPath.SITEMAP_FIRST.value: "sitemap",
        BestPath.PLAYWRIGHT.value: "rendered_dom",
    },
)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
