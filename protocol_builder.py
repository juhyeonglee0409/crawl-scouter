"""Rule-based execution protocol builder for ScoutReport."""

from __future__ import annotations

import json
import math
import re
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from schemas import (
    BestPath,
    ExecutionProtocol,
    GateStatus,
    ProtocolCollectionPlan,
    ProtocolConfig,
    ProtocolConnectionTest,
    ProtocolPagination,
    ProtocolPreCheck,
    ProtocolRetry,
    ProtocolStorage,
    ProtocolVerification,
    RenderMode,
    ScoutReport,
)

SENSITIVE_HEADER_RE = re.compile(
    r"^(authorization|cookie|set-cookie|x-api-key|x-auth-token|x-.*token.*|.*secret.*)$",
    re.IGNORECASE,
)

NON_DATA_API_RULES = [
    (
        re.compile(r"(^|[/_.-])(ad|ads|adservice|advertising|banner|gfp|veta)([/_.-]|$)", re.I),
        "ad_api",
        "ad endpoint",
    ),
    (
        re.compile(r"(^|[/_.-])(log|logs|collect|analytics|beacon|pixel|telemetry|metrics|events?)([/_.-]|$)", re.I),
        "tracking_api",
        "tracking/log endpoint",
    ),
    (
        re.compile(r"(^|[/_.-])(auth|login|logout|session|oauth|token|csrf)([/_.-]|$)", re.I),
        "auth_api",
        "auth/session endpoint",
    ),
]


def build_execution_protocol(
    report: ScoutReport,
    config: ProtocolConfig | None = None,
) -> ExecutionProtocol | None:
    config = config or ProtocolConfig()
    if not config.enabled:
        return None

    best_path, best_path_trace = choose_best_path_with_trace(report)
    notes = _base_notes(report, best_path)
    pre_check = _pre_check(report, best_path, notes)

    if best_path == BestPath.MANUAL_REVIEW.value:
        protocol = ExecutionProtocol(
            version="1.0",
            generated_at=_now(),
            target_url=report.url,
            best_path=best_path,
            best_path_trace=best_path_trace,
            pre_check=pre_check,
            connection_test=None,
            collection_plan=None,
            storage=None,
            verification=None,
            agent_prompt=None,
            notes=notes,
        )
        if config.agent_prompt_enabled:
            protocol.agent_prompt = _agent_prompt(protocol)
        return protocol

    fields = _fields(report)
    pagination = _pagination(report, notes, best_path)
    retry = ProtocolRetry(
        max_retries=3,
        backoff_seconds=[30, 60, 120],
        stop_on=["403", "login_redirect"],
    )
    source = _source_for_best_path(best_path)
    connection = _connection_test(report, best_path)
    selector_hints = _selector_hints(report, best_path)
    estimated_items = pagination.total_items
    collection = ProtocolCollectionPlan(
        source=source,
        fields=fields,
        pagination=pagination,
        delay_seconds=report.delay_used,
        retry=retry,
        estimated_items=estimated_items,
        estimated_time=_estimated_time(report, pagination),
        sample_record_hint=_sample_record_hint(report, fields),
        json_path_hints=_json_path_hints(report, best_path),
        selector_hints=selector_hints,
        wait_condition=_wait_condition(report, best_path, selector_hints),
    )
    storage = ProtocolStorage(
        format="csv",
        columns=_storage_columns(fields),
        filename_pattern=_filename_pattern(report),
        encoding="utf-8",
    )
    verification = ProtocolVerification(
        expected_row_count=estimated_items,
        null_ratio_threshold=0.05,
        dedup_key=_dedup_key(fields),
        sample_check_count=5,
    )
    protocol = ExecutionProtocol(
        version="1.0",
        generated_at=_now(),
        target_url=report.url,
        best_path=best_path,
        best_path_trace=best_path_trace,
        pre_check=pre_check,
        connection_test=connection,
        collection_plan=collection,
        storage=storage,
        verification=verification,
        agent_prompt=None,
        notes=notes,
    )
    if config.agent_prompt_enabled:
        protocol.agent_prompt = _agent_prompt(protocol)
    return protocol


def choose_best_path(report: ScoutReport) -> str:
    return choose_best_path_with_trace(report)[0]


def choose_best_path_with_trace(report: ScoutReport) -> tuple[str, list[str]]:
    trace: list[str] = []
    phase2 = _phase2(report)
    if report.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value:
        trace.append("Phase 1 rendering=verification_gate")
        gate_status = getattr(phase2, "gate_status", None) if phase2 else None
        if phase2 and gate_status == GateStatus.PASSED.value:
            trace.append("Phase 2 gate_status=passed")
            if _valid_observed_apis(report):
                trace.append("same-target 2xx JSON data API observed after browser verification")
                return BestPath.API_DIRECT.value, trace
            trace.append("browser verification passed but no reusable data API was verified")
            return BestPath.PLAYWRIGHT.value, trace
        trace.append(f"Phase 2 gate_status={gate_status or 'missing'}")
        trace.append("manual review required before collection planning")
        return BestPath.MANUAL_REVIEW.value, trace

    if _valid_sitemaps(report):
        trace.append("valid sitemap candidate available")
        trace.append("sitemap URL discovery is cheaper than probing page/API paths first")
        return BestPath.SITEMAP_FIRST.value, trace
    if _api_candidates(report):
        trace.append("usable data API candidate confirmed or strongly indicated")
        trace.append("API direct avoids brittle HTML selectors when endpoint shape is reusable")
        return BestPath.API_DIRECT.value, trace
    if phase2 and getattr(phase2, "ok", False) and not _phase1_has_data(report):
        trace.append("Phase 1 had no data evidence")
        trace.append("Phase 2 rendered content produced usable data evidence")
        return BestPath.PLAYWRIGHT.value, trace

    value = report.rendering_judgment.value or ""
    rendered = (
        phase2.rendered_judgment.value if phase2 and getattr(phase2, "ok", False) and phase2.rendered_judgment else ""
    )
    if (
        value.startswith("SSR_")
        or value == RenderMode.STATIC_HTML.value
        or rendered.startswith("SSR_")
        or rendered == RenderMode.STATIC_HTML.value
    ):
        trace.append(f"rendering={value}")
        trace.append("HTML contains enough data evidence for requests-first collection")
        return BestPath.REQUESTS.value, trace
    trace.append(f"rendering={value or 'unknown'}")
    trace.append("HTML data evidence is weak; browser rendering is the safer first collector")
    return BestPath.PLAYWRIGHT.value, trace


def safe_headers(headers: dict[str, str] | None) -> dict[str, str]:
    out = {}
    for key, value in (headers or {}).items():
        if SENSITIVE_HEADER_RE.search(str(key)):
            continue
        out[str(key)] = str(value)
    return out


def _pre_check(report: ScoutReport, best_path: str, notes: list[str]) -> ProtocolPreCheck:
    robots_status = _robots_status(report)
    terms_flag, terms_detail = _terms(report)
    login_required = _login_required(report)
    gate_status = (report.extra_signals or {}).get("gate_status") or GateStatus.NONE.value
    if report.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value and gate_status == GateStatus.NONE.value:
        gate_status = GateStatus.RESTRICTED.value

    if robots_status == "disallowed":
        notes.append("robots_warning: disallowed 상태입니다. 프로토콜은 생성하지만 실행 전 확인이 필요합니다.")
    if best_path == BestPath.SITEMAP_FIRST.value and _selected_sitemap_needs_verification(report):
        notes.append("sitemap 검증 필요: HTML catch-all 응답 가능성이 있습니다.")
    if login_required:
        notes.append("login_required: 세션 주입 또는 인증 범위 확인이 필요합니다.")

    return ProtocolPreCheck(
        robots_status=robots_status,
        robots_detail=_robots_detail(report),
        gate_status=gate_status,
        gate_detail=_gate_detail(report, gate_status),
        login_required=login_required,
        terms_flag=terms_flag,
        terms_detail=terms_detail,
        risk_level=_risk_level(robots_status, gate_status, login_required, terms_flag),
    )


def _connection_test(report: ScoutReport, best_path: str) -> ProtocolConnectionTest:
    headers = safe_headers(
        {
            "User-Agent": report.diagnostic_ua,
            "Accept": _accept_header(best_path),
            **((report.extra_signals or {}).get("request_headers") or {}),
        }
    )
    url = report.url
    expected_content_type = "text/html"
    hint = "HTML body에서 반복 구조와 selector를 확인합니다."
    if best_path == BestPath.API_DIRECT.value:
        url = _api_candidates(report)[0]["url"]
        expected_content_type = "application/json"
        hint = "JSON 응답의 배열, totalCount, pagination 필드를 확인합니다."
    elif best_path == BestPath.SITEMAP_FIRST.value:
        url = _valid_sitemaps(report)[0].url
        expected_content_type = "application/xml"
        hint = "sitemap URL 목록을 추출하고 각 상세 URL을 재진단합니다."
    elif best_path == BestPath.PLAYWRIGHT.value:
        hint = "Playwright로 렌더링 후 DOM과 XHR/fetch를 확인합니다."
    return ProtocolConnectionTest(
        method="GET",
        url=_absolute_url(url, report.url),
        headers=headers,
        expected_status=200,
        expected_content_type=expected_content_type,
        sample_response_hint=hint,
    )


def _pagination(report: ScoutReport, notes: list[str], best_path: str) -> ProtocolPagination:
    if best_path == BestPath.SITEMAP_FIRST.value:
        return ProtocolPagination("none", "sitemap URL list", None, None, None)

    extra = report.extra_signals or {}
    pg = extra.get("pagination")
    total = _total_count(report)
    per_page = _per_page(report)
    kinds = list(_get(pg, "kinds") or [])
    if not kinds and total is None:
        notes.append("pagination_unknown: 수동 확인 필요")
        return ProtocolPagination("unknown", None, None, None, None)
    if total is not None and per_page is not None and total <= per_page and not kinds:
        return ProtocolPagination("none", None, total, per_page, 1)
    if "cursor" in kinds:
        ptype = "cursor"
        pattern = "nextCursor/endCursor"
    elif "infinite_scroll" in kinds:
        ptype = "scroll"
        pattern = "scroll/loadMore"
    elif "query_param" in kinds:
        ptype = "page_param"
        pattern = "?page=N or ?offset=N"
    elif total is not None and per_page is not None and total > per_page:
        ptype = "page_param"
        pattern = "pagination link/path or ?page=N"
    else:
        ptype = "unknown"
        pattern = None
        notes.append("pagination_unknown: 수동 확인 필요")
    pages = math.ceil(total / per_page) if total and per_page else None
    return ProtocolPagination(ptype, pattern, total, per_page, pages)


def _base_notes(report: ScoutReport, best_path: str) -> list[str]:
    notes = [f"best_path: {best_path}"]
    official = (report.extra_signals or {}).get("official_paths")
    suggestion = _get(official, "korean_api_suggestion")
    if suggestion:
        notes.append(f"official_api_suggestion: {suggestion}")
    for link in (_get(official, "api_doc_links") or [])[:3]:
        notes.append(f"official_api_doc: {link}")
    if report.llm_interpretation:
        llm = report.llm_interpretation
        if llm.brief:
            notes.append(f"llm_brief: {llm.brief}")
        if llm.strategy and llm.strategy.briefing:
            notes.append(f"llm_strategy: {llm.strategy.briefing}")
    if best_path == BestPath.MANUAL_REVIEW.value:
        observed = _observed_api_urls(report)
        if observed:
            notes.append(f"observed_but_not_verified: {observed}")
        notes.extend(
            [
                "manual_review_checklist: 정상 브라우저 세션에서 콘텐츠가 보이는지 확인",
                "manual_review_checklist: CAPTCHA, verification gate, IP 제한, 권한 세션 요구를 구분",
                "manual_review_checklist: 클라이언트가 허용한 세션/헤더 제공 가능 여부 확인",
                "manual_review_checklist: 공식 API, sitemap, 승인된 export 경로를 먼저 확인",
            ]
        )
    return notes


def _agent_prompt(protocol: ExecutionProtocol) -> str:
    protocol_json = json.dumps(protocol.to_dict(), ensure_ascii=False, indent=2)
    return f"""아래는 크롤링 스카우터 진단기가 생성한 수집 프로토콜입니다.
이 프로토콜대로 Python 스크래퍼를 작성하십시오.

{protocol_json}

규칙:
- connection_test의 URL과 headers 그대로 사용
- delay_seconds를 time.sleep()으로 준수
- pagination 따라 전체 순회
- retry 규칙 적용 (max_retries, backoff_seconds, stop_on)
- storage의 format과 columns으로 저장
- verification 항목 마지막에 실행
- 에러는 stderr 로깅, 프로세스 계속
- 민감 header/cookie 값을 하드코딩하지 마십시오
- 민감 header 하드코딩 금지"""


def _source_for_best_path(best_path: str) -> str:
    return {
        BestPath.API_DIRECT.value: "api",
        BestPath.REQUESTS.value: "html",
        BestPath.SITEMAP_FIRST.value: "sitemap",
        BestPath.PLAYWRIGHT.value: "rendered_dom",
    }[best_path]


def _accept_header(best_path: str) -> str:
    if best_path == BestPath.API_DIRECT.value:
        return "application/json"
    if best_path == BestPath.SITEMAP_FIRST.value:
        return "application/xml,text/xml,*/*"
    return "text/html,application/xhtml+xml"


def _api_candidates(report: ScoutReport) -> list[dict]:
    out = []
    for api in _valid_observed_apis(report):
        classification = _classify_api_url(_get(api, "url"))
        out.append(
            {
                "url": _absolute_url(api.url, report.url),
                "source": "browser_observed",
                "status": api.status,
                "content_type": api.content_type,
                "api_kind": classification["kind"],
            }
        )
    for item in (report.extra_signals or {}).get("api_head") or []:
        if _get(item, "verification") == "confirmed" and _api_usable_for_collection(item):
            classification = _classify_api_url(_get(item, "url"))
            out.append(
                {
                    "url": _absolute_url(_get(item, "url"), report.url),
                    "source": "head",
                    "status": _get(item, "head_status"),
                    "content_type": _get(item, "content_type"),
                    "api_kind": classification["kind"],
                }
            )
    for item in (report.extra_signals or {}).get("api_grades") or []:
        if _get(item, "grade") in ("A", "B") and _api_usable_for_collection(item):
            classification = _classify_api_url(_get(item, "url"))
            out.append(
                {
                    "url": _absolute_url(_get(item, "url"), report.url),
                    "source": "static",
                    "status": None,
                    "content_type": None,
                    "api_kind": classification["kind"],
                }
            )
    return _dedupe_by_url(out)


def _valid_observed_apis(report: ScoutReport) -> list:
    phase2 = _phase2(report)
    apis = list(_get(phase2, "observed_apis") or [])
    return [
        api
        for api in apis
        if _get(api, "status") is not None
        and 200 <= _get(api, "status") < 300
        and "json" in (_get(api, "content_type") or "").lower()
        and _same_target_domain(_get(api, "url"), report.url)
        and _api_usable_for_collection(api)
    ]


def _observed_api_urls(report: ScoutReport) -> list[str]:
    phase2 = _phase2(report)
    return [_absolute_url(_get(api, "url"), report.url) for api in (_get(phase2, "observed_apis") or [])][:5]


def _valid_sitemaps(report: ScoutReport) -> list:
    return [
        sm
        for sm in report.sitemap_candidates
        if getattr(sm, "likely_valid", False) and "html" not in (getattr(sm, "head_content_type", "") or "").lower()
    ]


def _selected_sitemap_needs_verification(report: ScoutReport) -> bool:
    sitemaps = _valid_sitemaps(report)
    if not sitemaps:
        return False
    selected = sitemaps[0]
    return "html" in (getattr(selected, "head_content_type", "") or "").lower()


def _fields(report: ScoutReport) -> list[str]:
    ds = (report.extra_signals or {}).get("data_summary") or {}
    keys = _sample_keys(ds.get("sample_keys"))
    if not keys:
        keys = _sample_keys(_evidence_match(report, r"샘플 키:\s*\[([^\]]*)\]"))
    return keys or ["value"]


def _sample_record_hint(report: ScoutReport, fields: list[str]) -> dict[str, object]:
    ds = (report.extra_signals or {}).get("data_summary") or {}
    for key in ("sample_record", "sample_item", "sample"):
        sample = ds.get(key)
        if isinstance(sample, dict):
            return {str(k): _truncate_sample_value(v) for k, v in list(sample.items())[:12]}
    return {field: f"<{field}>" for field in fields[:12] if field}


def _json_path_hints(report: ScoutReport, best_path: str) -> list[str]:
    hints: list[str] = []
    ds = _primary_data_summary(report)
    winner = str(ds.get("winner") or "")
    winner_hint = _winner_to_json_path(winner)
    if winner_hint:
        hints.append(winner_hint)

    if best_path == BestPath.API_DIRECT.value:
        hints.extend(["$.items[*]", "$.data[*]", "$.results[*]", "$.products[*]", "$.rows[*]"])
        if _total_count(report) is not None:
            hints.extend(["$.totalCount", "$.total_count", "$.pagination.total"])
    elif best_path == BestPath.PLAYWRIGHT.value and winner.startswith("html."):
        hints.append("not_applicable: rendered DOM source")
    elif best_path == BestPath.REQUESTS.value and winner.startswith("html."):
        hints.append("not_applicable: HTML repeated-node source")
    elif best_path == BestPath.SITEMAP_FIRST.value:
        hints.append("not_applicable: sitemap XML URL list")

    return _dedupe_strings(hints)[:8]


def _selector_hints(report: ScoutReport, best_path: str) -> list[str]:
    if best_path in (BestPath.API_DIRECT.value, BestPath.SITEMAP_FIRST.value):
        return []

    hints: list[str] = []
    ds = _primary_data_summary(report)
    winner = str(ds.get("winner") or "")
    selector = _winner_to_css_selector(winner)
    if selector:
        hints.append(selector)
        variant = _attribute_selector_variant(selector)
        if variant:
            hints.append(variant)

    fields = _fields(report)
    if best_path in (BestPath.REQUESTS.value, BestPath.PLAYWRIGHT.value):
        hints.extend(_field_selector_hints(fields))

    return _dedupe_strings([hint for hint in hints if hint])[:8]


def _wait_condition(
    report: ScoutReport,
    best_path: str,
    selector_hints: list[str],
) -> str:
    if best_path == BestPath.API_DIRECT.value:
        api = _api_candidates(report)
        url = api[0]["url"] if api else "API URL"
        return f"http_response: GET {url} returns 2xx JSON"
    if best_path == BestPath.SITEMAP_FIRST.value:
        return "http_response: sitemap returns 2xx XML and URL list parses"
    if best_path == BestPath.REQUESTS.value:
        if selector_hints:
            return f"after GET: assert repeated selector count > 0 for {selector_hints[0]}"
        return "after GET: assert response contains expected fields"
    if best_path == BestPath.PLAYWRIGHT.value:
        prefix = "page.goto(wait_until='networkidle')"
        if report.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value:
            prefix = "page.goto(wait_until='networkidle') + wait 3000ms for verification"
        if selector_hints:
            return f"{prefix}; wait_for_selector('{selector_hints[0]}')"
        phase2 = _phase2(report)
        observed = _valid_observed_apis(report)
        if observed:
            first = _absolute_url(_get(observed[0], "url"), report.url)
            return f"{prefix}; wait_for_response('{first}')"
        if _get(phase2, "rendered_html_length"):
            return f"{prefix}; assert rendered HTML length >= {_get(phase2, 'rendered_html_length')}"
        return f"{prefix}; assert visible content/data evidence appears"
    return "manual_review: define wait condition after access is confirmed"


def _primary_data_summary(report: ScoutReport) -> dict:
    ex = report.extra_signals or {}
    if ex.get("data_summary"):
        return ex["data_summary"]
    phase2 = ex.get("phase2")
    judgment = _get(phase2, "rendered_judgment")
    if judgment:
        winner = _evidence_match_from_judgment(judgment, r"winner='([^']+)'")
        if winner:
            return {
                "winner": winner,
                "array_length": _to_int(_evidence_match_from_judgment(judgment, r"길이\s*([\d,]+)")),
                "sample_keys": _evidence_match_from_judgment(judgment, r"샘플 키:\s*\[([^\]]*)\]"),
            }
    return {}


def _winner_to_css_selector(winner: str) -> str | None:
    if not winner or not winner.startswith("html."):
        return None
    base = winner.split("#", 1)[0]
    parts = base.split(".", 2)
    if len(parts) < 3:
        return None
    tag = re.sub(r"[^a-zA-Z0-9_-]", "", parts[1]) or "*"
    class_label = parts[2].strip()
    if not class_label:
        return tag
    class_token = _css_class_token(class_label)
    if not class_token:
        return tag
    return f"{tag}.{class_token}"


def _css_class_token(class_label: str) -> str:
    token = class_label.strip().split()[0]
    token = re.sub(r"[^a-zA-Z0-9_-]", "-", token)
    if not token:
        return ""
    if re.match(r"^[0-9-]", token):
        return f"\\3{token[0]} {token[1:]}"
    return token


def _attribute_selector_variant(selector: str) -> str | None:
    match = re.match(r"^([a-zA-Z0-9_*:-]+)\.([^.\s]+)$", selector)
    if not match:
        return None
    tag, cls = match.groups()
    if cls.startswith("\\3"):
        return None
    return f'{tag}[class~="{cls}"]'


def _field_selector_hints(fields: list[str]) -> list[str]:
    stable_fields = []
    for field in fields:
        key = str(field).strip().lower()
        if not key or key in {"value", "text"}:
            continue
        if re.search(r"[^a-z0-9_-]", key):
            continue
        stable_fields.append(key)

    hints = []
    for key in stable_fields[:4]:
        hints.extend(
            [
                f'[data-testid*="{key}" i]',
                f'[itemprop="{key}"]',
                f'[class*="{key}" i]',
            ]
        )
    return hints


def _winner_to_json_path(winner: str) -> str | None:
    if not winner or winner.startswith("html."):
        return None
    base = winner.split("#", 1)[0].strip(".")
    if not base:
        return None
    tokens = [token for token in re.split(r"[.\s]+", base) if token and token not in ("inline", "jsonld", "next_data")]
    if not tokens:
        return "$[*]"
    return "$." + ".".join(tokens) + "[*]"


def _truncate_sample_value(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = str(value) if value is not None else None
        if isinstance(text, str) and len(text) > 80:
            return text[:77] + "..."
        return value
    if isinstance(value, list):
        return value[:3]
    if isinstance(value, dict):
        return {str(k): _truncate_sample_value(v) for k, v in list(value.items())[:5]}
    return str(value)[:80]


def _storage_columns(fields: list[str]) -> list[str]:
    columns = list(dict.fromkeys(fields + ["source_url", "fetched_at"]))
    return columns


def _dedup_key(fields: list[str]) -> str | None:
    for candidate in ("id", "url", "slug", "name", "title"):
        if candidate in fields:
            return candidate
    return None


def _filename_pattern(report: ScoutReport) -> str:
    host = (urlparse(report.url).hostname or "scout").replace(".", "_")
    return f"{host}_{{YYYYMMDD}}.csv"


def _estimated_time(report: ScoutReport, pagination: ProtocolPagination) -> str:
    if pagination.total_items and pagination.items_per_page:
        pages = pagination.total_pages or math.ceil(pagination.total_items / pagination.items_per_page)
        seconds = max(1, pages) * report.delay_used
        if seconds < 60:
            return f"약 {seconds:.0f}초"
        return f"약 {seconds / 60:.1f}분"
    return "규모 미상"


def _total_count(report: ScoutReport) -> int | None:
    pg = (report.extra_signals or {}).get("pagination")
    value = _to_int(_get(pg, "total_count"))
    if value is not None:
        return value
    return _to_int(_evidence_match(report, r"전체\(([\d,]+)\)"))


def _per_page(report: ScoutReport) -> int | None:
    pg = (report.extra_signals or {}).get("pagination")
    value = _to_int(_get(pg, "per_page"))
    if value is not None:
        return value
    ds = (report.extra_signals or {}).get("data_summary") or {}
    value = _to_int(ds.get("array_length"))
    if value is not None:
        return value
    return _to_int(_evidence_match(report, r"길이\s*([\d,]+)"))


def _phase1_has_data(report: ScoutReport) -> bool:
    if (report.extra_signals or {}).get("data_summary"):
        return True
    rx = re.compile(r"winner=")
    return any(rx.search(evidence.text) for evidence in report.rendering_judgment.evidence)


def _login_required(report: ScoutReport) -> bool:
    hay = " ".join(
        [
            report.url or "",
            report.http.title or "",
            report.http.meta_description or "",
        ]
    )
    return report.http.status_code == 401 or bool(
        re.search(r"login|log in|sign in|signin|로그인|계정|account", hay, re.IGNORECASE)
    )


def _terms(report: ScoutReport) -> tuple[bool, str]:
    official = (report.extra_signals or {}).get("official_paths")
    flag = bool(_get(official, "terms_prohibition_flag") or False)
    detail = _get(official, "terms_matched_context") or ""
    return flag, detail


def _robots_status(report: ScoutReport) -> str:
    if report.robots.allowed_for_ua is True:
        return "allowed"
    if report.robots.allowed_for_ua is False:
        return "disallowed"
    return "unknown"


def _robots_detail(report: ScoutReport) -> str:
    if report.robots.error:
        return report.robots.error
    return f"robots HTTP {report.robots.status_code}"


def _gate_detail(report: ScoutReport, gate_status: str) -> str:
    block_detail = (report.extra_signals or {}).get("block_detail") or {}
    provider = block_detail.get("provider") or "none"
    return f"{provider}; status={gate_status}"


def _risk_level(robots_status: str, gate_status: str, login_required: bool, terms_flag: bool) -> str:
    if gate_status in (GateStatus.RESTRICTED.value, GateStatus.NOT_ATTEMPTED.value, GateStatus.PHASE2_ERROR.value):
        return "restricted"
    if robots_status == "disallowed":
        return "high"
    if login_required or terms_flag or robots_status == "unknown":
        return "medium"
    return "low"


def _phase2(report: ScoutReport) -> Any | None:
    return (report.extra_signals or {}).get("phase2")


def _same_target_domain(api_url: str, target_url: str) -> bool:
    api_host = (urlparse(api_url or "").hostname or "").lower()
    target_host = (urlparse(target_url or "").hostname or "").lower()
    if not api_host or not target_host:
        return False
    return api_host == target_host or api_host.endswith("." + target_host) or target_host.endswith("." + api_host)


def _classify_api_url(url: str | None) -> dict:
    text = str(url or "").lower()
    path = urlparse(text).path.lower()
    hay = f"{path} {text}"
    for pattern, kind, reason in NON_DATA_API_RULES:
        if pattern.search(hay):
            return {
                "kind": kind,
                "usable_for_collection": False,
                "reason": reason,
            }
    return {
        "kind": "data_api",
        "usable_for_collection": True,
        "reason": "data-like endpoint",
    }


def _api_usable_for_collection(item: Any) -> bool:
    explicit = _get(item, "usable_for_collection")
    if explicit is not None:
        return bool(explicit)
    api_kind = _get(item, "api_kind")
    if api_kind is not None:
        return api_kind == "data_api"
    return bool(_classify_api_url(_get(item, "url"))["usable_for_collection"])


def _absolute_url(url: str | None, base_url: str) -> str:
    return urljoin(base_url, url or "")


def _sample_keys(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(v) for v in value]
    else:
        text = str(value)
        quoted = re.findall(r"['\"]([^'\"]+)['\"]", text)
        raw = quoted if quoted else [part.strip() for part in text.split(",")]
    return [key.strip().strip("[]'\" ") for key in raw if key.strip().strip("[]'\" ")]


def _evidence_match(report: ScoutReport, pattern: str) -> str | None:
    rx = re.compile(pattern)
    for judgment in [report.rendering_judgment, _get(_phase2(report), "rendered_judgment")]:
        if not judgment:
            continue
        for evidence in judgment.evidence:
            match = rx.search(evidence.text)
            if match:
                return match.group(1) if match.groups() else match.group(0)
    return None


def _evidence_match_from_judgment(judgment: Any, pattern: str) -> str | None:
    rx = re.compile(pattern)
    if not judgment:
        return None
    for evidence in judgment.evidence:
        match = rx.search(evidence.text)
        if match:
            return match.group(1) if match.groups() else match.group(0)
    return None


def _to_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    match = re.search(r"[\d,]+", str(value))
    if not match:
        return None
    try:
        return int(match.group(0).replace(",", ""))
    except ValueError:
        return None


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _dedupe_by_url(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for item in items:
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(item)
    return out


def _dedupe_strings(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
