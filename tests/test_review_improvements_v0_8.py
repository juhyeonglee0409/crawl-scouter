"""External review improvement regressions for v0.8 packaging and protocol quality."""

import os
import subprocess
import sys

import tomllib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from protocol_builder import build_execution_protocol
from report_html import format_html_report
from report_text import format_report
from schemas import (
    DEFAULT_UA,
    STRONG,
    VERSION,
    ApiHeadResult,
    BestPath,
    Evidence,
    GateStatus,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
)
from scouter import report_to_json
from signals_pro import ApiCandidate, OfficialPathSignal, PaginationSignal, grade_api_candidates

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
    return ScoutReport(
        url=overrides.pop("url", "https://example.com/products"),
        timestamp="2026-06-04 00:00:00",
        diagnostic_version=VERSION,
        diagnostic_ua=DEFAULT_UA,
        delay_used=2.0,
        robots=overrides.pop(
            "robots",
            RobotsResult(
                fetched=True,
                status_code=200,
                encoding_used="utf-8",
                parse_success=True,
                allowed_for_ua=True,
                crawl_delay=2.0,
                sitemaps=[],
                fallback_used=False,
                raw_size=20,
            ),
        ),
        http=HttpProbe(
            final_url="https://example.com/products",
            status_code=overrides.pop("status", 200),
            redirect_chain=[],
            content_type="text/html",
            encoding="utf-8",
            content_length=1234,
            response_headers={},
            title=overrides.pop("title", "Products"),
            meta_description="Product catalog",
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=overrides.pop(
            "rendering",
            Judgment(
                "SSR_FULL (1회 수집으로 충분 추정)",
                0.9,
                [
                    Evidence(
                        "데이터 배열 winner='products' (점수 0.9, 길이 20, 샘플 키: ['id', 'name', 'price'])",
                        STRONG,
                        "required",
                    )
                ],
            ),
        ),
        sitemap_candidates=[],
        extra_signals=extra,
    )


print("\n=== 1) Version and packaging consistency ===")
check("VERSION is 0.10.1", VERSION == "0.10.1", VERSION)
check("DEFAULT_UA keeps Charles Smith persona with current version", DEFAULT_UA == "CharlesSmith/0.10.1", DEFAULT_UA)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
help_run = subprocess.run(
    [sys.executable, os.path.join(root, "scouter.py"), "--help"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check("CLI help shows v0.10.1", help_run.returncode == 0 and "Crawl Scout Diagnostic v0.10.1" in help_run.stdout)

with open(os.path.join(root, "pyproject.toml"), "rb") as f:
    pyproject = tomllib.load(f)
deps = pyproject["project"]["dependencies"]
optional = pyproject["project"]["optional-dependencies"]
check("anthropic is optional LLM dependency", "anthropic" not in deps and "anthropic" in optional["llm"])
check("curl_cffi is optional transport dependency", "curl_cffi" in optional["curl_cffi"])
dev_deps = pyproject["project"]["optional-dependencies"]["dev"]
check("mypy is registered as dev dependency", "mypy" in dev_deps)
check("mypy checks source modules", "scouter.py" in pyproject["tool"]["mypy"]["files"])
check("mypy checks untyped function bodies", pyproject["tool"]["mypy"].get("check_untyped_defs") is True)
check("mypy rejects incomplete function signatures", pyproject["tool"]["mypy"].get("disallow_incomplete_defs") is True)


print("\n=== 2) API candidate classification and demotion ===")
apis = grade_api_candidates(
    '<script>fetch("/api/items?page=1"); fetch("/api/log/collect"); fetch("/api/auth/session")</script>'
)
by_url = {api.url: api for api in apis}
check(
    "data API remains usable",
    by_url["/api/items?page=1"].grade == "A"
    and by_url["/api/items?page=1"].api_kind == "data_api"
    and by_url["/api/items?page=1"].usable_for_collection is True,
)
check(
    "tracking API is demoted",
    by_url["/api/log/collect"].grade == "D"
    and by_url["/api/log/collect"].api_kind == "tracking_api"
    and by_url["/api/log/collect"].usable_for_collection is False,
)
check(
    "auth API is demoted",
    by_url["/api/auth/session"].grade == "D"
    and by_url["/api/auth/session"].api_kind == "auth_api"
    and by_url["/api/auth/session"].usable_for_collection is False,
)

tracking_only = build_execution_protocol(
    base_report(
        extra_signals={
            "data_summary": {
                "winner": "products",
                "array_length": 20,
                "sample_keys": "'id', 'name'",
            },
            "api_grades": [ApiCandidate("/api/log/collect", "A", "fetch 호출", "tracking_api", False)],
            "official_paths": OfficialPathSignal([], False, None, None, False, None),
        }
    )
)
check(
    "tracking-only API does not choose api_direct",
    tracking_only.best_path == BestPath.REQUESTS.value,
    tracking_only.best_path,
)


print("\n=== 3) Best Path trace and protocol 5a hints ===")
api_report = base_report(
    extra_signals={
        "data_summary": {
            "winner": "products",
            "array_length": 20,
            "sample_keys": "'id', 'name', 'price'",
        },
        "api_head": [ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD confirmed")],
        "pagination": PaginationSignal(["query_param"], 100, 20, True, False),
        "official_paths": OfficialPathSignal([], False, None, None, False, None),
    }
)
api_protocol = build_execution_protocol(api_report)
api_report.protocol = api_protocol
check(
    "protocol includes best_path_trace",
    api_protocol.best_path == BestPath.API_DIRECT.value
    and any("usable data API" in item for item in api_protocol.best_path_trace),
    api_protocol.best_path_trace,
)
check(
    "sample_record_hint comes from sample keys",
    api_protocol.collection_plan.sample_record_hint
    == {
        "id": "<id>",
        "name": "<name>",
        "price": "<price>",
    },
    api_protocol.collection_plan.sample_record_hint,
)
check("json_path_hints includes common API array paths", "$.items[*]" in api_protocol.collection_plan.json_path_hints)
html = format_html_report(api_report)
check("HTML exposes Best Path Trace details", "Best Path Trace" in html and "usable data API" in html)
json_out = report_to_json(api_report)
check(
    "JSON protocol includes trace and 5a hints",
    "best_path_trace" in json_out["protocol"]
    and "sample_record_hint" in json_out["protocol"]["collection_plan"]
    and "json_path_hints" in json_out["protocol"]["collection_plan"],
)


print("\n=== 4) Protocol 5b selector and wait hints ===")
html_report = base_report(
    extra_signals={
        "data_summary": {
            "winner": "html.div.quote#0",
            "array_length": 10,
            "sample_keys": "'text', 'author'",
        },
        "official_paths": OfficialPathSignal([], False, None, None, False, None),
    }
)
html_protocol = build_execution_protocol(html_report)
check(
    "HTML winner becomes CSS selector hint",
    "div.quote" in html_protocol.collection_plan.selector_hints
    and 'div[class~="quote"]' in html_protocol.collection_plan.selector_hints,
    html_protocol.collection_plan.selector_hints,
)
check(
    "requests wait condition asserts selector count",
    html_protocol.collection_plan.wait_condition.startswith("after GET: assert repeated selector count")
    and "div.quote" in html_protocol.collection_plan.wait_condition,
    html_protocol.collection_plan.wait_condition,
)

phase2_dom = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.CSR.value,
    ok=True,
    rendered_url="https://example.com/js",
    rendered_html_length=5000,
    rendered_title="Quotes",
    rendered_judgment=Judgment(
        "SSR_STATIC (HTML 구조 데이터, 페이지네이션 확인 권장)",
        0.8,
        [
            Evidence(
                "데이터 배열 winner='html.div.quote#0' (점수 0.66, 길이 10, 샘플 키: ['text', 'author'])",
                STRONG,
                "required",
            )
        ],
    ),
    observed_apis=[],
)
playwright_report = base_report(
    rendering=Judgment(RenderMode.CSR.value, 0.6, [Evidence("초기 HTML 데이터 미발견 - CSR 의심", STRONG, "required")]),
    extra_signals={"phase2": phase2_dom},
)
playwright_protocol = build_execution_protocol(playwright_report)
check(
    "playwright DOM-only wait condition uses networkidle and selector",
    playwright_protocol.best_path == BestPath.PLAYWRIGHT.value
    and "networkidle" in playwright_protocol.collection_plan.wait_condition
    and "wait_for_selector('div.quote')" in playwright_protocol.collection_plan.wait_condition,
    playwright_protocol.collection_plan.wait_condition,
)
check(
    "api_direct keeps CSS selector hints empty and waits for JSON",
    api_protocol.collection_plan.selector_hints == []
    and api_protocol.collection_plan.wait_condition.startswith("http_response: GET")
    and "2xx JSON" in api_protocol.collection_plan.wait_condition,
)

api_report.protocol = api_protocol
json_5b = report_to_json(api_report)
html_5b = format_html_report(playwright_report)
check(
    "JSON includes 5b selector/wait fields",
    "selector_hints" in json_5b["protocol"]["collection_plan"]
    and "wait_condition" in json_5b["protocol"]["collection_plan"],
)
playwright_report.protocol = playwright_protocol
html_5b = format_html_report(playwright_report)
check("HTML protocol summary exposes wait condition", "wait_for_selector" in html_5b and "div.quote" in html_5b)


print("\n=== 5) Manual review and robots wording ===")
manual_report = base_report(
    url="https://target.example/",
    status=429,
    title="Security Checkpoint",
    rendering=Judgment(RenderMode.VERIFICATION_GATE.value, 1.0, [Evidence("verification gate", STRONG, "required")]),
    extra_signals={
        "phase2": PlaywrightPhase2Result(
            attempted=True,
            trigger=RenderMode.VERIFICATION_GATE.value,
            ok=False,
            observed_apis=[],
            gate_status=GateStatus.RESTRICTED.value,
        ),
        "gate_status": GateStatus.RESTRICTED.value,
    },
)
manual_protocol = build_execution_protocol(manual_report)
check(
    "manual_review notes include checklist",
    manual_protocol.best_path == BestPath.MANUAL_REVIEW.value
    and sum(1 for note in manual_protocol.notes if note.startswith("manual_review_checklist:")) >= 3,
)
check("manual_review emits recovery plan", len(manual_protocol.recovery_plan) >= 3, manual_protocol.recovery_plan)
check("manual_review broad URL requests resolution", manual_protocol.url_resolution_needed is True)
check("manual_review restricted gate marks profile/session likely", manual_protocol.profile_or_session_likely_needed is True)
check("manual_review does not recommend Arthur inspect", manual_protocol.arthur_inspect_recommended is False)
check(
    "manual_review JSON exposes recovery controls",
    manual_protocol.to_dict()["recovery_plan"]
    and manual_protocol.to_dict()["url_resolution_needed"] is True
    and manual_protocol.to_dict()["profile_or_session_likely_needed"] is True
    and manual_protocol.to_dict()["arthur_inspect_recommended"] is False,
)

robots_404_report = base_report(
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
        error="robots 404",
    )
)
text_report = format_report(robots_404_report)
check(
    "robots 4xx wording avoids broad allow phrase",
    "RFC 9309 해석: 전체 허용" not in text_report and "robots 기준 제한 신호 없음" in text_report,
)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
