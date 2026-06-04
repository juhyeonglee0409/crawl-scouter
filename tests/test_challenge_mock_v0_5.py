"""v0.5 challenge mock 테스트셋.

1차 마일스톤용 회귀망:
  · 7개 anti-bot provider fixture가 provider로 식별되는가
  · 차단 페이지가 렌더링 판정으로 흘러가지 않고 VERIFICATION_GATE로 보류되는가
  · HTML 리포트가 challenge를 비용 플래그로 표현하는가
  · 정상 페이지는 차단으로 오탐하지 않는가
"""

import os
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import detect_access_control_provider, detect_gate
from rendering import detect_frameworks, judge_rendering_v01
from report_html import format_html_report
from schemas import HttpProbe, Judgment, RenderMode, RobotsResult, ScoutReport


@dataclass
class ChallengeMock:
    name: str
    expected_provider: str | None
    status: int
    headers: dict
    html: str
    title: str | None = None
    redirects: list[str] | None = None


def make_http(mock: ChallengeMock) -> HttpProbe:
    return HttpProbe(
        final_url="https://example.com/products",
        status_code=mock.status,
        redirect_chain=mock.redirects or ["https://example.com/products"],
        content_type="text/html",
        encoding="utf-8",
        content_length=len(mock.html.encode("utf-8")),
        response_headers=mock.headers,
        title=mock.title,
        meta_description=None,
        elapsed_ms=100,
    )


def make_report(mock: ChallengeMock, judgment: Judgment, block_detail: dict) -> ScoutReport:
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
            crawl_delay=1.0,
            sitemaps=[],
            fallback_used=False,
            raw_size=20,
            final_url="https://example.com/robots.txt",
            redirect_chain=["https://example.com/robots.txt"],
        ),
        http=make_http(mock),
        frameworks=[],
        rendering_judgment=judgment,
        sitemap_candidates=[],
        extra_signals={"block_detail": block_detail},
    )


CHALLENGE_MOCKS = [
    ChallengeMock(
        name="Cloudflare",
        expected_provider="Cloudflare",
        status=403,
        headers={"cf-mitigated": "challenge", "server": "cloudflare", "cf-ray": "abc123"},
        title="Just a moment...",
        html="<html><title>Just a moment...</title><body>Checking your browser. Ray ID: abc123</body></html>",
    ),
    ChallengeMock(
        name="DataDome",
        expected_provider="DataDome",
        status=403,
        headers={"x-datadome": "1", "Set-Cookie": "datadome=abc123; path=/"},
        html="<html><body>blocked by dd.js</body></html>",
    ),
    ChallengeMock(
        name="Vercel",
        expected_provider="Vercel",
        status=200,
        headers={"x-vercel-mitigated": "1"},
        title="Security Checkpoint",
        html="<html><title>Security Checkpoint</title><body>security checkpoint</body></html>",
    ),
    ChallengeMock(
        name="Akamai",
        expected_provider="Akamai",
        status=403,
        headers={"x-akamai-transformed": "9", "Set-Cookie": "_abck=abc; path=/"},
        html="<html><body>Access denied</body></html>",
    ),
    ChallengeMock(
        name="PerimeterX",
        expected_provider="PerimeterX",
        status=403,
        headers={"Set-Cookie": "_pxhd=abc; path=/"},
        html="<html><body><div id='px-captcha'>captcha</div></body></html>",
    ),
    ChallengeMock(
        name="Kasada",
        expected_provider="Kasada",
        status=403,
        headers={"x-kpsdk-ct": "abc"},
        html="<html><body>Request blocked</body></html>",
    ),
    ChallengeMock(
        name="Imperva",
        expected_provider="Imperva",
        status=403,
        headers={"x-iinfo": "9-123", "Set-Cookie": "incap_ses_123=abc; path=/"},
        html="<html><body>_Incapsula_ incident</body></html>",
    ),
    ChallengeMock(
        name="Unknown Mitigation",
        expected_provider=None,
        status=403,
        headers={},
        html="<html><body>denied</body></html>",
    ),
]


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


print("\n=== 1) provider fixtures → provider/block/render/html risk ===")
for mock in CHALLENGE_MOCKS:
    http = make_http(mock)
    provider, signals, _ = detect_access_control_provider(mock.headers, mock.html)
    if mock.expected_provider:
        check(f"{mock.name} provider 식별", provider == mock.expected_provider, f"got={provider!r} signals={signals!r}")
    else:
        check(f"{mock.name} provider 미식별", provider is None, f"got={provider!r}")

    block = detect_gate(http, mock.html, mock.title)
    check(f"{mock.name} blocked", block.access_restricted, block.reason)
    if mock.expected_provider:
        check(f"{mock.name} detect_gate provider", block.provider == mock.expected_provider, f"got={block.provider!r}")
    else:
        check(f"{mock.name} Unknown Mitigation", block.is_unknown_mitigation, block.reason)

    judgment = judge_rendering_v01(mock.html, http, detect_frameworks(mock.html))
    check(f"{mock.name} → VERIFICATION_GATE", judgment.value == RenderMode.VERIFICATION_GATE.value, judgment.value)

    report = make_report(
        mock,
        judgment,
        {
            "provider": block.provider,
            "is_unknown_mitigation": block.is_unknown_mitigation,
            "provider_signals": block.provider_signals,
        },
    )
    html_report = format_html_report(report)
    check(
        f"{mock.name} HTML 리포트 verification 비용", "Verification 비용" in html_report and "구현 비용" in html_report
    )
    if mock.expected_provider:
        check(f"{mock.name} HTML provider 표시", mock.expected_provider in html_report)
    else:
        check(
            f"{mock.name} HTML 미식별 표시", "미식별 verification" in html_report or "Unknown Mitigation" in html_report
        )


print("\n=== 2) 정상/경계 fixture는 challenge 아님 ===")
normal = ChallengeMock(
    name="Normal page",
    expected_provider=None,
    status=200,
    headers={},
    title="Products",
    html="<html><body>" + "<p>real product content</p>" * 8 + "</body></html>",
)
normal_http = make_http(normal)
normal_block = detect_gate(normal_http, normal.html, normal.title)
normal_judgment = judge_rendering_v01(normal.html, normal_http, detect_frameworks(normal.html))
check("정상 페이지 blocked 아님", not normal_block.access_restricted)
check("정상 페이지 VERIFICATION_GATE 아님", normal_judgment.value != RenderMode.VERIFICATION_GATE.value)

edge = ChallengeMock(
    name="Checkpoint word only",
    expected_provider=None,
    status=200,
    headers={},
    title="Git guide",
    html="<html><body>" + "<p>checkpoint commit log</p>" * 8 + "</body></html>",
)
edge_http = make_http(edge)
edge_block = detect_gate(edge_http, edge.html, edge.title)
check("'checkpoint' 단어 단독 오탐 없음", not edge_block.access_restricted)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
