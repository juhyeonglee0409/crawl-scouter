"""v0.4 Playwright 2단계 검증.

실사이트 없이 합성 HTML과 localhost mock 서버만 사용한다.
Playwright/Chromium이 없는 환경에서는 graceful fallback 자체를 통과 조건으로 본다.
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playwright_phase2 import (
    analyze_rendered_html_for_phase2,
    run_playwright_phase2,
    should_run_playwright_phase2,
)
from report_text import format_report
from schemas import (
    BrowserApiObservation,
    BrowserCookieObservation,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
    SitemapCandidate,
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


print("\n=== 1) v0.4 트리거 판정 ===")
check("CSR이면 2단계 실행", should_run_playwright_phase2(Judgment(RenderMode.CSR.value, 0.5)))
check(
    "CSR_SUSPECTED이면 2단계 실행", should_run_playwright_phase2(Judgment("CSR_SUSPECTED (2단계 Playwright 필요)", 0.5))
)
check("SSR이면 2단계 생략", not should_run_playwright_phase2(Judgment("SSR_FULL (1회 수집으로 충분 추정)", 0.9)))


print("\n=== 2) 렌더 HTML 1단계 재분석 ===")
items = [{"id": i, "name": f"Item {i}", "price": 1000 + i, "rating": 4.5} for i in range(1, 9)]
next_data = {"props": {"pageProps": {"items": items}}}
rendered = (
    "<html><head><title>Rendered</title></head><body>"
    f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script>'
    "</body></html>"
)
rendered_http, rendered_frameworks, rendered_judgment = analyze_rendered_html_for_phase2(
    "https://example.com/products", rendered
)
check("렌더 HTML HttpProbe 길이 계산", rendered_http.content_length == len(rendered.encode("utf-8")))
check("렌더 HTML 프레임워크 재탐지", len(rendered_frameworks) >= 1)
check("렌더 HTML 판정이 CSR에서 개선", rendered_judgment.value.startswith("SSR_"), rendered_judgment.value)


print("\n=== 3) phase2 JSON/리포트 직렬화 ===")
phase2 = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.CSR.value,
    ok=True,
    rendered_url="https://example.com/products",
    rendered_html_length=12345,
    rendered_title="Rendered",
    rendered_judgment=rendered_judgment,
    observed_apis=[
        BrowserApiObservation(
            url="https://example.com/api/items",
            method="GET",
            resource_type="fetch",
            status=200,
            content_type="application/json",
        )
    ],
    cookies=[
        BrowserCookieObservation(
            name="sessionid",
            domain="example.com",
            path="/",
            secure=True,
            http_only=True,
            same_site="Lax",
        )
    ],
)
report = ScoutReport(
    url="https://example.com/products",
    timestamp="2026-06-03 00:00:00",
    diagnostic_version="0.1",
    diagnostic_ua="TestUA",
    delay_used=0,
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
        final_url="https://example.com/robots.txt",
        redirect_chain=["https://example.com/robots.txt"],
    ),
    http=HttpProbe(
        final_url="https://example.com/products",
        status_code=200,
        redirect_chain=["https://example.com/products"],
        content_type="text/html",
        encoding="utf-8",
        content_length=100,
        response_headers={},
        title="Shell",
        meta_description=None,
        elapsed_ms=10,
    ),
    frameworks=[],
    rendering_judgment=Judgment(RenderMode.CSR.value, 0.5),
    sitemap_candidates=[SitemapCandidate("https://example.com/sitemap.xml", "common_path", 404, None, False)],
    extra_signals={"phase2": phase2},
)
as_json = report_to_json(report)
as_text = format_report(report)
check("JSON에 phase2 포함", "phase2" in as_json)
check("관찰 API는 A급으로 직렬화", as_json["phase2"]["observed_apis"][0]["grade"] == "A")
check("쿠키 값은 저장하지 않음", "value" not in as_json["phase2"]["cookies"][0])
check("리포트에 브라우저 시도 섹션 포함", "Browser attempt" in as_text)
check("리포트에 추천 섹션 포함", "Recommendation" in as_text)


print("\n=== 4) localhost CSR mock - Playwright 있으면 실제 실행 ===")


class CsrHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/items":
            body = json.dumps({"items": [{"id": i, "name": f"Local {i}", "price": i} for i in range(1, 8)]}).encode(
                "utf-8"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        body = b"""<!doctype html>
<html><head><title>CSR Mock</title></head>
<body><div id="root"></div>
<script>
document.cookie = "phase2_seen=1; path=/";
fetch('/api/items').then(r => r.json()).then(data => {
  const root = document.getElementById('root');
  const ul = document.createElement('ul');
  data.items.forEach(item => {
    const li = document.createElement('li');
    li.textContent = item.name + ' ' + item.price;
    ul.appendChild(li);
  });
  root.appendChild(ul);
});
</script></body></html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


server = HTTPServer(("127.0.0.1", 0), CsrHandler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    url = f"http://127.0.0.1:{server.server_port}/"
    result = run_playwright_phase2(url, ua="Phase2TestUA", delay=0, timeout_ms=5000, settle_ms=250)
    check("2단계 결과는 항상 attempted", result.attempted)
    if result.ok:
        check(
            "localhost fetch API 관찰",
            any("/api/items" in api.url and api.status == 200 for api in result.observed_apis),
            [api.to_dict() for api in result.observed_apis],
        )
        check(
            "localhost 쿠키 관찰",
            any(c.name == "phase2_seen" for c in result.cookies),
            [c.to_dict() for c in result.cookies],
        )
        check("렌더 HTML 확보", (result.rendered_html_length or 0) > 0)
    else:
        check("Playwright 실패도 graceful fallback", bool(result.error), result.error or "")
finally:
    server.shutdown()
    server.server_close()


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
