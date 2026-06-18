"""Playwright Phase 2 browser diagnostic."""

from __future__ import annotations

import re
import time
from typing import Any, Optional
from urllib.parse import urlparse

from api_body_summary import (
    MAX_JSON_BODY_BYTES,
    is_allowed_json_api_scope,
    is_json_content_type,
    redact_url_secrets,
    summarize_json_response_body,
)
from fetcher import META_DESC_RE, TITLE_RE
from rendering import analyze_html_content_profile, detect_frameworks, judge_rendering_v01
from schemas import (
    DEFAULT_DELAY,
    DEFAULT_UA,
    PLAYWRIGHT_SETTLE_MS,
    PLAYWRIGHT_TIMEOUT_MS,
    BrowserApiObservation,
    BrowserCookieObservation,
    FrameworkDetection,
    GateStatus,
    HttpProbe,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
)

_PHASE2_API_LIMIT = 30
_CHALLENGE_EXTRA_WAIT_MS = 3_000
_CHALLENGE_TITLE_RE = re.compile(
    r"just a moment|security checkpoint|vercel security checkpoint|"
    r"access denied|attention required",
    re.IGNORECASE,
)


def should_run_playwright_phase2(rendering: Judgment) -> bool:
    """CSR/CSR_SUSPECTED/verification gate 판정이면 브라우저 2단계를 실행."""
    value = (rendering.value or "").lower()
    return value == RenderMode.CSR.value or value.startswith("csr_suspected") or _is_verification_gate_trigger(value)


def _phase2_failure(
    trigger: str,
    message: str,
    elapsed_ms: Optional[int] = None,
    *,
    status_code: Optional[int] = None,
    rendered_url: Optional[str] = None,
    rendered_html_length: Optional[int] = None,
    rendered_title: Optional[str] = None,
    challenge_passed: Optional[bool] = None,
    challenge_reason: Optional[str] = None,
    gate_status: Optional[GateStatus | str] = None,
    attempted: bool = True,
) -> PlaywrightPhase2Result:
    gate_status_value = gate_status.value if isinstance(gate_status, GateStatus) else gate_status
    return PlaywrightPhase2Result(
        attempted=attempted,
        trigger=trigger,
        ok=False,
        error=message,
        elapsed_ms=elapsed_ms,
        status_code=status_code,
        rendered_url=rendered_url,
        rendered_html_length=rendered_html_length,
        rendered_title=rendered_title,
        challenge_passed=challenge_passed,
        challenge_reason=challenge_reason,
        gate_status=gate_status_value,
    )


def _http_probe_from_rendered_html(
    final_url: str,
    html: str,
    *,
    status_code: int = 200,
    headers: Optional[dict] = None,
    elapsed_ms: int = 0,
) -> HttpProbe:
    """page.content() 결과를 기존 1단계 판정 함수에 다시 태우기 위한 probe."""
    headers = headers or {}
    title = None
    meta_desc = None
    m = TITLE_RE.search(html or "")
    if m:
        title = m.group(1).strip()[:200]
    m = META_DESC_RE.search(html or "")
    if m:
        meta_desc = m.group(1).strip()[:300]

    return HttpProbe(
        final_url=final_url,
        status_code=status_code,
        redirect_chain=[final_url],
        content_type=headers.get("content-type") or "text/html",
        encoding="utf-8",
        content_length=len((html or "").encode("utf-8")),
        response_headers=headers,
        title=title,
        meta_description=meta_desc,
        elapsed_ms=elapsed_ms,
    )


def analyze_rendered_html_for_phase2(
    final_url: str,
    html: str,
    *,
    status_code: int = 200,
    headers: Optional[dict] = None,
    elapsed_ms: int = 0,
) -> tuple[HttpProbe, list[FrameworkDetection], Judgment]:
    """렌더링 HTML에 대해 1단계 렌더링 분석을 재실행."""
    rendered_http = _http_probe_from_rendered_html(
        final_url, html, status_code=status_code, headers=headers, elapsed_ms=elapsed_ms
    )
    rendered_frameworks = detect_frameworks(html or "")
    rendered_judgment = judge_rendering_v01(html or "", rendered_http, rendered_frameworks)
    return rendered_http, rendered_frameworks, rendered_judgment


def _dedupe_observed_apis(
    observations: list[BrowserApiObservation],
) -> list[BrowserApiObservation]:
    deduped: list[BrowserApiObservation] = []
    seen = set()
    for obs in observations:
        key = (obs.method.upper(), obs.url)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(obs)
        if len(deduped) >= _PHASE2_API_LIMIT:
            break
    return deduped


def _is_verification_gate_trigger(trigger: str) -> bool:
    return (trigger or "").lower() == RenderMode.VERIFICATION_GATE.value


def phase2_wait_plan(
    trigger: str,
    *,
    settle_ms: int = PLAYWRIGHT_SETTLE_MS,
    challenge_extra_wait_ms: int = _CHALLENGE_EXTRA_WAIT_MS,
) -> tuple[int, int]:
    """일반 CSR settle과 verification gate 추가 대기 시간을 계산."""
    return (
        settle_ms,
        challenge_extra_wait_ms if _is_verification_gate_trigger(trigger) else 0,
    )


def _has_data_evidence(judgment: Optional[Judgment]) -> bool:
    return bool(judgment and any("winner=" in e.text for e in judgment.evidence))


def _title_has_challenge_signature(title: Optional[str]) -> bool:
    return bool(title and _CHALLENGE_TITLE_RE.search(title))


def _same_target_domain(api_url: str, target_url: str) -> bool:
    api_host = (urlparse(api_url).hostname or "").lower()
    target_host = (urlparse(target_url).hostname or "").lower()
    if not api_host or not target_host:
        return False
    return api_host == target_host or api_host.endswith("." + target_host) or target_host.endswith("." + api_host)


def is_valid_gate_api_evidence(
    api: BrowserApiObservation,
    target_url: str,
) -> bool:
    """Gate 통과 보조 신호로 인정할 수 있는 XHR/fetch만 선별."""
    content_type = (api.content_type or "").lower()
    return (
        api.status is not None
        and 200 <= api.status < 300
        and "json" in content_type
        and _same_target_domain(api.url, target_url)
    )


def valid_gate_api_evidence(
    observations: list[BrowserApiObservation],
    target_url: str,
) -> list[BrowserApiObservation]:
    return [api for api in observations if is_valid_gate_api_evidence(api, target_url)]


def judge_challenge_phase2_pass(
    *,
    phase1_html: str = "",
    rendered_html: str = "",
    rendered_title: Optional[str] = None,
    status_code: Optional[int] = None,
    rendered_judgment: Optional[Judgment] = None,
    observed_apis: Optional[list[BrowserApiObservation]] = None,
    target_url: str = "",
) -> tuple[GateStatus, str]:
    """Challenge 뒤 콘텐츠가 브라우저에서 확인됐는지 판정.

    Solver나 우회 헤더가 아니라 일반 브라우저 로드 결과만 평가한다.
    """
    status_ok = status_code is not None and 200 <= status_code < 300
    title_ok = not _title_has_challenge_signature(rendered_title)

    phase1_profile = analyze_html_content_profile(phase1_html or "")
    rendered_profile = analyze_html_content_profile(rendered_html or "")
    visible_text_grew = rendered_profile.visible_text_chars > phase1_profile.visible_text_chars * 3
    meaningful_nodes_grew = rendered_profile.meaningful_nodes > phase1_profile.meaningful_nodes + 5
    api_evidence = bool(valid_gate_api_evidence(observed_apis or [], target_url))
    auxiliary_ok = visible_text_grew or meaningful_nodes_grew or api_evidence

    if status_ok and title_ok and auxiliary_ok:
        return GateStatus.PASSED, "verification 통과됨 (브라우저 자동 해소)"

    reasons = []
    if not status_ok:
        reasons.append(f"HTTP {status_code if status_code is not None else 'unknown'}")
    if not title_ok:
        reasons.append("gate title 유지")
    if not auxiliary_ok:
        reasons.append("콘텐츠 증가 미약")
    detail = ", ".join(reasons) if reasons else "통과 신호 부족"
    return GateStatus.RESTRICTED, (f"Playwright로도 미통과. CAPTCHA 또는 고급 접근 제어 추정. ({detail})")


def run_playwright_phase2(
    url: str,
    *,
    ua: str = DEFAULT_UA,
    delay: float = DEFAULT_DELAY,
    trigger: str = "",
    timeout_ms: int = PLAYWRIGHT_TIMEOUT_MS,
    settle_ms: int = PLAYWRIGHT_SETTLE_MS,
    phase1_html: str = "",
    phase1_status_code: Optional[int] = None,
    challenge_extra_wait_ms: int = _CHALLENGE_EXTRA_WAIT_MS,
) -> PlaywrightPhase2Result:
    """CSR 의심 페이지에 대해 Playwright 2단계를 수행.

    수집 범위: 첫 로드의 렌더 HTML, XHR/fetch 응답 목록, 설정된 쿠키.
    Playwright 미설치/브라우저 미설치/타임아웃은 모두 graceful fallback으로 기록한다.
    """
    started = time.time()
    trigger = trigger or "CSR/CSR_SUSPECTED"
    challenge_trigger = _is_verification_gate_trigger(trigger)

    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except Exception as e:
        gate_status = GateStatus.NOT_ATTEMPTED if challenge_trigger else None
        return _phase2_failure(
            trigger,
            f"Playwright 사용 불가({type(e).__name__}: {e}). playwright install chromium 필요 가능",
            challenge_passed=False if challenge_trigger else None,
            challenge_reason=("Playwright 미설치 또는 import 실패로 Phase 2 미시도" if challenge_trigger else None),
            gate_status=gate_status,
            attempted=False if challenge_trigger else True,
        )

    observed: list[BrowserApiObservation] = []
    document_response: dict[str, Any] = {"status": None, "headers": {}, "url": None}
    browser = None
    context = None
    try:
        if delay and delay > 0:
            time.sleep(delay)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(user_agent=ua)
            page = context.new_page()

            def on_response(response):
                request = response.request
                if request.resource_type == "document":
                    document_response["status"] = response.status
                    document_response["headers"] = response.headers
                    document_response["url"] = response.url
                if request.resource_type not in ("xhr", "fetch"):
                    return
                headers = response.headers
                content_type = headers.get("content-type")
                body_summary = None
                if is_json_content_type(content_type) and is_allowed_json_api_scope(response.url, url):
                    try:
                        body_summary = summarize_json_response_body(
                            url=response.url,
                            target_url=url,
                            status=response.status,
                            resource_type=request.resource_type,
                            content_type=content_type,
                            headers=headers,
                            body=response.body(),
                            max_bytes=MAX_JSON_BODY_BYTES,
                        )
                    except Exception as exc:
                        body_summary = {
                            "captured": False,
                            "parse_status": "capture_error",
                            "reason": f"{type(exc).__name__}: {exc}",
                            "byte_length": None,
                            "max_bytes": MAX_JSON_BODY_BYTES,
                            "url": redact_url_secrets(response.url),
                        }
                observed.append(
                    BrowserApiObservation(
                        url=redact_url_secrets(response.url),
                        method=request.method,
                        resource_type=request.resource_type,
                        status=response.status,
                        content_type=content_type,
                        body_summary=body_summary,
                    )
                )

            def on_request_failed(request):
                if request.resource_type not in ("xhr", "fetch"):
                    return
                observed.append(
                    BrowserApiObservation(
                        url=redact_url_secrets(request.url),
                        method=request.method,
                        resource_type=request.resource_type,
                        status=None,
                        content_type=None,
                        error=request.failure or "request failed",
                    )
                )

            page.on("response", on_response)
            page.on("requestfailed", on_request_failed)

            response = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            settle_wait_ms, extra_wait_ms = phase2_wait_plan(
                trigger,
                settle_ms=settle_ms,
                challenge_extra_wait_ms=challenge_extra_wait_ms,
            )
            if settle_wait_ms > 0:
                page.wait_for_timeout(settle_wait_ms)
            if extra_wait_ms > 0:
                page.wait_for_timeout(extra_wait_ms)

            rendered_html = page.content()
            rendered_title = page.title()
            rendered_url = page.url
            response_headers = document_response["headers"] or (response.headers if response is not None else {})
            status_code = response.status if response is not None else phase1_status_code
            if status_code is None:
                status_code = 200
            elapsed_ms = int((time.time() - started) * 1000)

            _, rendered_frameworks, rendered_judgment = analyze_rendered_html_for_phase2(
                rendered_url,
                rendered_html,
                status_code=status_code,
                headers=response_headers,
                elapsed_ms=elapsed_ms,
            )

            challenge_passed = None
            challenge_reason = None
            gate_status = None
            if challenge_trigger:
                gate_status, challenge_reason = judge_challenge_phase2_pass(
                    phase1_html=phase1_html,
                    rendered_html=rendered_html,
                    rendered_title=rendered_title,
                    status_code=status_code,
                    rendered_judgment=rendered_judgment,
                    observed_apis=_dedupe_observed_apis(observed),
                    target_url=url,
                )
                challenge_passed = gate_status == GateStatus.PASSED
                if not challenge_passed:
                    return _phase2_failure(
                        trigger,
                        challenge_reason,
                        elapsed_ms,
                        status_code=status_code,
                        rendered_url=rendered_url,
                        rendered_html_length=len(rendered_html.encode("utf-8")),
                        rendered_title=rendered_title,
                        challenge_passed=False,
                        challenge_reason=challenge_reason,
                        gate_status=gate_status,
                    )

            cookies = [
                BrowserCookieObservation(
                    name=c.get("name", ""),
                    domain=c.get("domain", ""),
                    path=c.get("path", ""),
                    secure=bool(c.get("secure")),
                    http_only=bool(c.get("httpOnly")),
                    same_site=c.get("sameSite"),
                )
                for c in context.cookies()
            ]

            return PlaywrightPhase2Result(
                attempted=True,
                trigger=trigger,
                ok=True,
                elapsed_ms=elapsed_ms,
                status_code=status_code,
                rendered_url=rendered_url,
                rendered_html_length=len(rendered_html.encode("utf-8")),
                rendered_title=rendered_title,
                rendered_frameworks=rendered_frameworks,
                rendered_judgment=rendered_judgment,
                observed_apis=_dedupe_observed_apis(observed),
                cookies=cookies,
                challenge_passed=challenge_passed,
                challenge_reason=challenge_reason,
                gate_status=gate_status.value if isinstance(gate_status, GateStatus) else gate_status,
            )
    except PlaywrightTimeoutError as e:
        challenge_reason = (
            "Playwright로도 미통과. CAPTCHA 또는 고급 접근 제어 추정. (timeout)" if challenge_trigger else None
        )
        return _phase2_failure(
            trigger,
            challenge_reason or f"Playwright 타임아웃({type(e).__name__}: {e}) - 1단계 결과만으로 판단하세요",
            int((time.time() - started) * 1000),
            challenge_passed=False if challenge_trigger else None,
            challenge_reason=challenge_reason,
            gate_status=GateStatus.PHASE2_ERROR if challenge_trigger else None,
        )
    except Exception as e:
        challenge_reason = "Playwright로도 미통과. CAPTCHA 또는 고급 접근 제어 추정." if challenge_trigger else None
        return _phase2_failure(
            trigger,
            challenge_reason or f"Playwright 실패({type(e).__name__}: {e}) - 1단계 결과만으로 판단하세요",
            int((time.time() - started) * 1000),
            challenge_passed=False if challenge_trigger else None,
            challenge_reason=challenge_reason,
            gate_status=GateStatus.PHASE2_ERROR if challenge_trigger else None,
        )
    finally:
        try:
            if context is not None:
                context.close()
            if browser is not None:
                browser.close()
        except Exception:
            pass
