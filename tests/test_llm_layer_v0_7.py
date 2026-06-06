"""v0.7 LLM interpretation layer fixture tests."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llm_layer import (
    MockLLMClient,
    build_llm_payload,
    parse_llm_response,
    sanitize_for_llm,
    set_brief,
)
from report_html import format_html_report
from schemas import (
    STRONG,
    ApiHeadResult,
    Evidence,
    HttpProbe,
    Judgment,
    LLMConfig,
    RobotsResult,
    ScoutReport,
)
from scouter import _attach_llm_interpretation, report_to_json, scout
from signals_pro import ApiCandidate, OfficialPathSignal, PaginationSignal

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


def normal_json(extra=None):
    payload = {
        "data_type": {
            "data_type_name": "상품 카탈로그",
            "item_count": "약 235건",
            "key_fields": "id, name, price",
            "summary": "상품 목록 데이터입니다.",
        },
        "strategy": {
            "briefing": "API 직접 호출을 우선 검토합니다.",
            "confidence_note": "관찰 API와 데이터 키가 일치합니다.",
        },
        "gate_interpretation": {
            "interpretation": "접근 제어 신호는 낮습니다.",
            "practical_impact": "추가 비용은 작습니다.",
            "fallback": "requests 경로를 확인합니다.",
            "added_difficulty": "low",
            "added_time": "추가 없음",
        },
        "terms_interpretation": {
            "interpretation": "약관 문맥은 견적 변수입니다.",
            "nuance": "최종 판단 전 확인합니다.",
            "recommendation": "공식 API 문서를 먼저 봅니다.",
            "is_legal_judgment": True,
        },
    }
    if extra:
        payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


def base_report(**overrides):
    extra = overrides.pop(
        "extra_signals",
        {
            "data_summary": {
                "winner": "products",
                "array_length": 20,
                "sample_keys": "'id', 'name', 'price'",
            },
            "pagination": PaginationSignal(["query_param"], 235, 20, True, False),
            "api_grades": [ApiCandidate("/api/products?token=abc", "A", "fetch 호출")],
            "api_head": [
                ApiHeadResult(
                    "/api/products?token=abc",
                    "A",
                    "A",
                    200,
                    "application/json",
                    "confirmed",
                    "HEAD 확인",
                )
            ],
            "official_paths": OfficialPathSignal(
                ["https://example.com/developers?token=secret"],
                False,
                None,
                None,
                True,
                "자동화된 수단으로 수집하지 말라는 문맥이 있습니다.",
            ),
        },
    )
    return ScoutReport(
        url=overrides.pop("url", "https://example.com/products?session=abc"),
        timestamp="2026-06-03 00:00:00",
        diagnostic_version="0.8.1",
        diagnostic_ua="CharlesSmith/0.8.1",
        delay_used=2.0,
        robots=RobotsResult(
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
        http=HttpProbe(
            final_url=overrides.pop("final_url", "https://example.com/products?session=abc"),
            status_code=200,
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
        rendering_judgment=Judgment(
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
        sitemap_candidates=[],
        extra_signals=extra,
    )


print("\n=== 1) 기본 동작 ===")
off_report = base_report()
_attach_llm_interpretation(
    off_report,
    LLMConfig(enabled=False),
    MockLLMClient(normal_json()),
)
off_json = report_to_json(off_report)
check(
    "LLM off → report None, JSON 키 없음",
    off_report.llm_interpretation is None and "llm_interpretation" not in off_json,
)

try:
    scout("not-a-url", "UA", None, lambda step: None)
    positional_ok = False
except ValueError:
    positional_ok = True
except TypeError:
    positional_ok = False
check("scout(url, ua, delay, progress) positional 호환", positional_ok)


print("\n=== 2) mock 정상 ===")
mock = MockLLMClient(
    responses=[
        (normal_json(), {"input_tokens": 100, "output_tokens": 50}),
        ("핵심은 API 직접 호출입니다.", {"input_tokens": 20, "output_tokens": 10}),
    ]
)
ok_report = base_report()
_attach_llm_interpretation(ok_report, LLMConfig(enabled=True), mock)
interp = ok_report.llm_interpretation
check(
    "mock LLM 정상 JSON → LLMInterpretation 전체 채워짐",
    interp is not None and interp.data_type and interp.strategy and interp.gate and interp.terms,
)
check("batch_mode=True → call 2회", len(mock.calls) == 2, len(mock.calls))

single_mock = MockLLMClient(
    responses=[
        normal_json({"strategy": None, "gate_interpretation": None, "terms_interpretation": None}),
        normal_json({"data_type": None, "gate_interpretation": None, "terms_interpretation": None}),
        normal_json({"data_type": None, "strategy": None, "terms_interpretation": None}),
        normal_json({"data_type": None, "strategy": None, "gate_interpretation": None}),
        "개별 호출 병합 완료",
    ]
)
single_report = base_report()
_attach_llm_interpretation(single_report, LLMConfig(enabled=True, batch_mode=False), single_mock)
single_interp = single_report.llm_interpretation
check(
    "batch_mode=False → call 최대 5회",
    len(single_mock.calls) == 5
    and single_interp.data_type
    and single_interp.strategy
    and single_interp.gate
    and single_interp.terms,
    len(single_mock.calls),
)


print("\n=== 3) 파싱 ===")
fenced = parse_llm_response("```json\n" + normal_json() + "\n```")
check("JSON 코드펜스 파싱", fenced.data_type is not None and fenced.error is None)

surrounded = parse_llm_response("설명\n" + normal_json() + "\n끝")
check("JSON 앞뒤 설명 텍스트 제거", surrounded.strategy is not None and surrounded.error is None)

partial = parse_llm_response(json.dumps({"strategy": {"briefing": "ok"}}, ensure_ascii=False))
check(
    "부분 실패: 누락 섹션 None, 성공 섹션 유지",
    partial.strategy is not None and partial.data_type is None and partial.error is None,
)

legal = parse_llm_response(normal_json())
check("is_legal_judgment 강제 False", legal.terms is not None and legal.terms.is_legal_judgment is False)


print("\n=== 4) 에러 ===")
timeout_report = base_report()
_attach_llm_interpretation(timeout_report, LLMConfig(enabled=True), MockLLMClient("__TIMEOUT__"))
check("mock 타임아웃 → error='timeout'", timeout_report.llm_interpretation.error == "timeout")

rate_ok_mock = MockLLMClient(
    responses=[
        "__RATE_LIMIT__",
        (normal_json(), {"input_tokens": 1, "output_tokens": 1}),
        "brief",
    ]
)
rate_ok_report = base_report()
_attach_llm_interpretation(rate_ok_report, LLMConfig(enabled=True), rate_ok_mock)
check(
    "mock rate limit → 1회 재시도 후 성공",
    rate_ok_report.llm_interpretation.error is None and len(rate_ok_mock.calls) == 3,
    len(rate_ok_mock.calls),
)

rate_fail_report = base_report()
_attach_llm_interpretation(
    rate_fail_report, LLMConfig(enabled=True), MockLLMClient(responses=["__RATE_LIMIT__", "__RATE_LIMIT__"])
)
check("mock rate limit → 2회 실패 시 error='rate_limit'", rate_fail_report.llm_interpretation.error == "rate_limit")

refusal_report = base_report()
_attach_llm_interpretation(refusal_report, LLMConfig(enabled=True), MockLLMClient("sorry, I cannot help"))
check(
    "mock 거부 → fallback + error='refusal'",
    refusal_report.llm_interpretation.error == "refusal" and refusal_report.llm_interpretation.data_type is not None,
)


print("\n=== 5) 위생 ===")
pii_report = base_report(
    extra_signals={
        "data_summary": {"sample_keys": "'email', 'password', 'name'", "array_length": 3},
        "api_grades": [ApiCandidate("/api/users?token=abc", "A", "fetch 호출")],
        "official_paths": OfficialPathSignal([], False, None, None, False, None),
    }
)
sanitized = sanitize_for_llm(pii_report)
check(
    "PII 키 치환",
    sanitized["data_type_input"]["sample_keys"] == ["[PII_FIELD]", "[PII_FIELD]", "name"],
    sanitized["data_type_input"]["sample_keys"],
)
check(
    "URL query 제거 (report.url + api_candidates)",
    sanitized["url"] == "https://example.com/products"
    and sanitized["strategy_input"]["api_candidates"][0]["url"] == "/api/users",
)

long_text = "가" * 250
long_report = base_report(
    title=long_text,
    description=long_text,
    extra_signals={"official_paths": OfficialPathSignal([], False, None, None, True, long_text)},
)
long_sanitized = sanitize_for_llm(long_report)
check(
    "200자 truncate",
    len(long_sanitized["page_title"]) == 200
    and len(long_sanitized["meta_description"]) == 200
    and len(long_sanitized["terms_input"]["matched_context"]) == 200,
)

html_report = base_report(
    extra_signals={
        "raw_html": "<html>SECRET</html>",
        "data_summary": {"sample_keys": "'name'", "array_length": 1},
    }
)
payload = build_llm_payload(sanitize_for_llm(html_report), LLMConfig(enabled=True))
check("HTML 원문 payload 미포함", "<html>SECRET</html>" not in json.dumps(payload, ensure_ascii=False))


print("\n=== 6) 출력 ===")
long_field = "x" * 600
long_interp = parse_llm_response(
    normal_json(
        {
            "data_type": {
                "data_type_name": long_field,
                "item_count": long_field,
                "key_fields": long_field,
                "summary": long_field,
            }
        }
    )
)
check("각 필드 500자 상한", len(long_interp.data_type.summary) == 500)

set_brief(long_interp, "b" * 600)
check("brief 500자 상한", len(long_interp.brief) == 500)

forbidden = parse_llm_response(
    normal_json(
        {
            "strategy": {"briefing": "불법 위법 표현", "confidence_note": "위법"},
        }
    )
)
set_brief(forbidden, "불법 위법")
dumped = json.dumps(forbidden.to_dict(), ensure_ascii=False)
check("금지어 필터 — 통합 + brief", "불법" not in dumped and "위법" not in dumped)

html_on_report = base_report()
html_on_report.llm_interpretation = ok_report.llm_interpretation
html_on = format_html_report(html_on_report)
check("HTML 리포트 LLM 섹션 표시", 'id="llm-interpretation"' in html_on and "Executive Brief" in html_on)

html_off = format_html_report(base_report())
check("HTML 리포트 LLM off → 섹션 없음", 'id="llm-interpretation"' not in html_off)

json_on = report_to_json(html_on_report)
check(
    "JSON 직렬화에 llm_interpretation 포함",
    "llm_interpretation" in json_on and json_on["llm_interpretation"]["data_type"],
)

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
help_run = subprocess.run(
    [sys.executable, os.path.join(root, "scouter.py"), "--help"],
    capture_output=True,
    text=True,
    encoding="utf-8",
)
check(
    "CLI --llm 플래그 동작",
    help_run.returncode == 0 and "--llm" in help_run.stdout and "--llm-model" in help_run.stdout,
)


print("\n=== 7) 토큰/비용 ===")
check(
    "metadata → total_input_tokens/total_output_tokens",
    interp.total_input_tokens == 120 and interp.total_output_tokens == 60,
    interp.to_dict(),
)
check("cost_estimate_usd 계산", interp.cost_estimate_usd == 0.00126, interp.cost_estimate_usd)


print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
