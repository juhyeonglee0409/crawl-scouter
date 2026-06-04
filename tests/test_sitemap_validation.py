"""2차 품질선: sitemap HEAD 검증 회귀.

SPA catch-all이 /sitemap.xml에도 HTML을 돌려주는 경우를 sitemap으로
오판하지 않는지 합성 fixture로 확인한다.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from report_html import format_html_report
from report_text import format_report
from robots import classify_sitemap_head_response, probe_sitemap_candidates
from schemas import (
    STRONG,
    ApiHeadResult,
    Evidence,
    HttpProbe,
    Judgment,
    RobotsResult,
    ScoutReport,
    SitemapCandidate,
)
from scouter import report_to_json

passed = failed = 0


def check(label, condition, detail=""):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        suffix = f" - {detail}" if detail else ""
        print(f"FAIL  {label}{suffix}")
        failed += 1


class MockResponse:
    def __init__(self, status_code, content_type=None):
        self.status_code = status_code
        self.headers = {}
        if content_type is not None:
            self.headers["content-type"] = content_type


class MockFetcher:
    def __init__(self, routes):
        self.routes = routes
        self.head_calls = []

    def head(self, url):
        self.head_calls.append(url)
        status, content_type = self.routes.get(url, (404, "text/html"))
        return MockResponse(status, content_type)


def base_report(sitemap_candidates=None, extra_signals=None):
    return ScoutReport(
        url="https://example.com/products",
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.5",
        diagnostic_ua="TestUA",
        delay_used=1.0,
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
            final_url="https://example.com/robots.txt",
            redirect_chain=["https://example.com/robots.txt"],
        ),
        http=HttpProbe(
            final_url="https://example.com/products",
            status_code=200,
            redirect_chain=["https://example.com/products"],
            content_type="text/html",
            encoding="utf-8",
            content_length=2000,
            response_headers={},
            title="Products",
            meta_description=None,
            elapsed_ms=50,
        ),
        frameworks=[],
        rendering_judgment=Judgment(
            "SSR_FULL (1회 수집으로 충분 추정)",
            0.9,
            [Evidence("데이터 배열 winner='items'", STRONG, "required")],
        ),
        sitemap_candidates=sitemap_candidates or [],
        extra_signals=extra_signals or {},
    )


print("\n=== 1) HEAD Content-Type 분류 ===")
ok, reason = classify_sitemap_head_response(
    "https://example.com/sitemap.xml", "common_path", 200, "text/html; charset=utf-8"
)
check("HEAD 200 + text/html은 sitemap 아님", not ok)
check("text/html 거절 사유 표시", "HTML catch-all" in reason, reason)

ok, reason = classify_sitemap_head_response("https://example.com/sitemap.xml", "common_path", 200, "application/xml")
check("application/xml은 sitemap 후보", ok, reason)

ok, reason = classify_sitemap_head_response(
    "https://example.com/sitemap.xml.gz", "common_path", 200, "application/octet-stream"
)
check(".gz + octet-stream은 sitemap 후보", ok, reason)

ok, reason = classify_sitemap_head_response("https://example.com/sitemap.xml", "robots", 200, None)
check("robots 지시어 + sitemap 경로 + CT 없음은 보류성 후보", ok, reason)

ok, reason = classify_sitemap_head_response("https://example.com/sitemap.xml", "robots", 405, None)
check("robots 지시어 + HEAD 405는 직접 유효 판정 아님", not ok, reason)
check("HEAD 405는 GET 확인 필요 사유", "GET 확인 필요" in reason, reason)


print("\n=== 2) probe_sitemap_candidates false positive 회귀 ===")
robots_sitemap = "https://example.com/sitemap.xml"
fetcher = MockFetcher(
    {
        robots_sitemap: (200, "text/html; charset=utf-8"),
    }
)
candidates = probe_sitemap_candidates(fetcher, "https://example.com/products", [robots_sitemap])
check("robots sitemap 후보는 기록됨", any(c.url == robots_sitemap for c in candidates))
target = [c for c in candidates if c.url == robots_sitemap][0]
check("robots sitemap text/html은 likely_valid False", not target.likely_valid)
check("검증 사유 저장", "HTML catch-all" in target.validation_reason, target.validation_reason)


print("\n=== 3) Best Path에서 invalid sitemap 제외 ===")
invalid_sitemap = SitemapCandidate(
    "https://example.com/sitemap.xml",
    "robots",
    200,
    "text/html; charset=utf-8",
    False,
    "Content-Type text/html; charset=utf-8 → HTML catch-all 가능성",
)
api_report = base_report(
    sitemap_candidates=[invalid_sitemap],
    extra_signals={
        "api_head": [
            ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD 200 + application/json")
        ]
    },
)
html = format_html_report(api_report)
check("invalid sitemap보다 api_direct 우선", "권장 방식</span><strong>api_direct</strong>" in html)
check("유효 sitemap 후보 없음 표시", "유효 sitemap 후보 없음" in html)

requests_report = base_report(sitemap_candidates=[invalid_sitemap])
requests_html = format_html_report(requests_report)
check("invalid sitemap만 있으면 requests로 하강", "권장 방식</span><strong>requests</strong>" in requests_html)

text = format_report(requests_report)
check("텍스트 리포트에 sitemap 검증 사유 표시", "HTML catch-all 가능성" in text)

as_json = report_to_json(requests_report)
json_sm = as_json["sitemap_candidates"][0]
check("JSON에 sitemap content-type 포함", json_sm["head_content_type"] == "text/html; charset=utf-8")
check("JSON에 sitemap 검증 사유 포함", "HTML catch-all" in json_sm["validation_reason"])


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
