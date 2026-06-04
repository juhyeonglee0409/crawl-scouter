"""v0.5 HTML 리포트 검증.

효율성 중심 섹션 순서, Best Path 우선순위, 비용 플래그, 접힘 evidence를 합성 fixture로 확인한다.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from report_html import format_html_report
from report_text import format_report
from schemas import (
    STRONG,
    ApiHeadResult,
    BrowserApiObservation,
    Evidence,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    RobotsResult,
    ScoutReport,
    SitemapCandidate,
)
from signals_pro import OfficialPathSignal, PaginationSignal, SelectorStability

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
    robots_allowed = overrides.pop("robots_allowed", True)
    status = overrides.pop("status", 200)
    title = overrides.pop("title", "Products")
    rendering = overrides.pop(
        "rendering",
        Judgment(
            "SSR_FULL (1회 수집으로 충분 추정)",
            0.9,
            [
                Evidence(
                    "데이터 배열 winner='items' (점수 0.91, 길이 20, 샘플 키: ['id', 'name', 'price'])", STRONG, "bonus"
                )
            ],
        ),
    )
    return ScoutReport(
        url=overrides.pop("url", "https://example.com/products"),
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.5",
        diagnostic_ua="TestUA",
        delay_used=1.0,
        robots=RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used="utf-8",
            parse_success=True,
            allowed_for_ua=robots_allowed,
            crawl_delay=1.0,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
            final_url="https://example.com/robots.txt",
            redirect_chain=["https://example.com/robots.txt"],
        ),
        http=HttpProbe(
            final_url="https://example.com/products",
            status_code=status,
            redirect_chain=["https://example.com/products"],
            content_type="text/html",
            encoding="utf-8",
            content_length=1234,
            response_headers={},
            title=title,
            meta_description=None,
            elapsed_ms=80,
        ),
        frameworks=[],
        rendering_judgment=rendering,
        sitemap_candidates=overrides.pop("sitemap_candidates", []),
        extra_signals=overrides.pop("extra_signals", {}),
    )


print("\n=== 1) 섹션 순서 + foldable evidence + escape ===")
phase2 = PlaywrightPhase2Result(
    attempted=True,
    trigger=RenderMode.CSR.value,
    ok=True,
    rendered_url="https://example.com/products",
    rendered_html_length=9000,
    rendered_title="Rendered",
    rendered_judgment=Judgment(
        "SSR_FULL (1회 수집으로 충분 추정)",
        0.9,
        [Evidence("데이터 배열 winner='customers' (점수 0.88, 길이 10, 샘플 키: ['email', 'phone'])", STRONG, "bonus")],
    ),
    observed_apis=[
        BrowserApiObservation(
            url="https://example.com/api/customers",
            method="GET",
            resource_type="fetch",
            status=200,
            content_type="application/json",
        )
    ],
)
report = base_report(
    robots_allowed=False,
    title="<script>alert(1)</script>",
    sitemap_candidates=[SitemapCandidate("https://example.com/sitemap.xml", "robots", 200, "application/xml", True)],
    extra_signals={
        "phase2": phase2,
        "data_summary": {
            "winner": "customers",
            "array_length": 10,
            "sample_keys": "'email', 'phone', 'name'",
        },
        "pagination": PaginationSignal(["query_param"], 100, 20, False, False),
        "official_paths": OfficialPathSignal(
            [],
            False,
            None,
            None,
            True,
            "자동화된 수단을 이용한 scraping은 사전 승인 없이 금지",
        ),
        "selector_stability": SelectorStability("unstable", 0.8, 8, 10, False, False, ["난수 클래스 비율 높음"]),
    },
)
html = format_html_report(report)
order = [
    html.index("Best Path"),
    html.index("Estimated Work"),
    html.index("Data Map"),
    html.index("Blockers &amp; Risks"),
    html.index("Phase 1 상세"),
    html.index("Phase 2 상세"),
]
check("섹션 순서가 효율성 중심", order == sorted(order), order)
check("sitemap이 API보다 우선", "권장 방식</span><strong>sitemap_first</strong>" in html)
check("evidence는 details로 접힘", '<details class="evidence">' in html)
check("근거 텍스트가 details 안쪽에 위치", html.index("Phase 1 evidence") < html.index("데이터 배열 winner"))
check("title HTML escape", "&lt;script&gt;alert(1)&lt;/script&gt;" in html)
check("raw script title 미노출", "<script>alert(1)</script>" not in html)
check("robots를 비용 플래그로 표현", "robots 비용" in html and "재작업 시간" in html)
check("PII를 처리 비용으로 표현", "PII 처리 비용" in html)
check("약관을 검토 비용으로 표현", "약관 검토 비용" in html)
check("브라우저 관찰 API 표시", "https://example.com/api/customers" in html)


print("\n=== 2) Best Path 우선순위 회귀 ===")
api_report = base_report(
    extra_signals={
        "api_head": [
            ApiHeadResult("/api/items", "A", "A", 200, "application/json", "confirmed", "HEAD 200 + application/json")
        ]
    }
)
api_html = format_html_report(api_report)
check("API 후보가 있으면 api_direct", "권장 방식</span><strong>api_direct</strong>" in api_html)

requests_report = base_report()
requests_html = format_html_report(requests_report)
check("SSR/STATIC이면 requests", "권장 방식</span><strong>requests</strong>" in requests_html)

playwright_report = base_report(
    rendering=Judgment(RenderMode.CSR.value, 0.6, [Evidence("본문 매우 작음 - CSR 의심", STRONG, "required")])
)
playwright_html = format_html_report(playwright_report)
check("CSR이고 API 없으면 playwright", "권장 방식</span><strong>playwright</strong>" in playwright_html)

phase2_dom_only = PlaywrightPhase2Result(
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
csr_phase2_report = base_report(
    rendering=Judgment(RenderMode.CSR.value, 0.6, [Evidence("초기 HTML 데이터 미발견 - CSR 의심", STRONG, "required")]),
    extra_signals={"phase2": phase2_dom_only},
)
csr_phase2_html = format_html_report(csr_phase2_report)
check("Phase 2 DOM에서만 데이터가 보이면 playwright", "권장 방식</span><strong>playwright</strong>" in csr_phase2_html)

phase2_api_report = base_report(
    rendering=Judgment(RenderMode.CSR.value, 0.6, [Evidence("초기 HTML 데이터 미발견 - CSR 의심", STRONG, "required")]),
    extra_signals={
        "phase2": PlaywrightPhase2Result(
            attempted=True,
            trigger=RenderMode.CSR.value,
            ok=True,
            rendered_url="https://example.com/js",
            rendered_html_length=5000,
            rendered_title="API App",
            rendered_judgment=phase2_dom_only.rendered_judgment,
            observed_apis=[
                BrowserApiObservation(
                    url="https://example.com/api/items",
                    method="GET",
                    resource_type="fetch",
                    status=200,
                    content_type="application/json",
                )
            ],
        )
    },
)
phase2_api_html = format_html_report(phase2_api_report)
check("Phase 2 관찰 API가 있으면 api_direct", "권장 방식</span><strong>api_direct</strong>" in phase2_api_html)


print("\n=== 3) PII 없음/비용 플래그 없음 경계 ===")
clean_report = base_report(
    extra_signals={
        "data_summary": {
            "winner": "products",
            "array_length": 50,
            "sample_keys": "'id', 'name', 'price'",
        }
    }
)
clean_html = format_html_report(clean_report)
check("PII 키 없으면 PII 플래그 없음", "PII 처리 비용" not in clean_html)
check("비용 플래그 없음 문구", "뚜렷한 비용 플래그 없음" in clean_html)


print("\n=== 4) robots 429은 비용 플래그, 전체 허용 문구 아님 ===")
robots_429_report = base_report()
robots_429_report.robots.status_code = 429
robots_429_report.robots.parse_success = False
robots_429_report.robots.allowed_for_ua = None
robots_429_report.robots.error = "robots 429 → rate limit/challenge 가능성, 정책 확인 보류"
text_429 = format_report(robots_429_report)
html_429 = format_html_report(robots_429_report)
check("텍스트 리포트 robots 429 보류 표시", "Status:    unavailable — HTTP 429 (rate limit/verification)" in text_429)
check("텍스트 리포트 robots 429 전체 허용 미표시", "RFC 9309 해석: 전체 허용" not in text_429)
check("HTML 리포트 robots 확인 비용 표시", "robots 확인 비용" in html_429)
check("HTML 리포트 robots 불명 이유 표시", "불명 (robots.txt 429 rate limit/verification)" in html_429)

print("\n=== 5) evidence totalCount를 Data Map/Estimated Work에 반영 ===")
books_like = base_report(
    rendering=Judgment(
        "SSR_PARTIAL (페이지네이션 추적 필요)",
        1.0,
        [
            Evidence(
                "데이터 배열 winner='html.article.product_pod#2' (점수 0.82, 길이 20, 샘플 키: ['name', 'price'])",
                STRONG,
                "required",
            ),
            Evidence("일부만 받음 — 받은 배열(20) < 전체(1000) → 일부만", STRONG, "bonus"),
        ],
    ),
    extra_signals={},
)
books_html = format_html_report(books_like)
check("Phase 1 evidence 총량을 Data Map에 표시", "총 1,000개" in books_html)
check("Phase 1 evidence 총량으로 시간 추산", "~1,000개" in books_html and "페이지당 20개" in books_html)

auro_like = base_report(
    rendering=Judgment(
        "SSR_PARTIAL (페이지네이션 추적 필요)",
        1.0,
        [
            Evidence(
                "데이터 배열 winner='html.div.flex_flex-col_w-full#4' (점수 0.7, 길이 3, 샘플 키: ['name', 'title'])",
                STRONG,
                "required",
            ),
            Evidence(
                "일부만 받음 — 받은 배열(3) < 전체(235) → 일부만. 전체 수집엔 페이지네이션 추적 필요", STRONG, "bonus"
            ),
        ],
    ),
    extra_signals={},
)
auro_html = format_html_report(auro_like)
check("다른 evidence 총량도 Data Map에 표시", "총 235개" in auro_html)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
