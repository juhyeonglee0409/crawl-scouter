"""HTML report formatting and efficiency-first recommendation logic."""

from __future__ import annotations

import json
import re
from html import escape as html_escape
from typing import Any, Optional
from urllib.parse import urlparse

from schemas import (
    ApiHeadResult,
    BestPath,
    BrowserApiObservation,
    GateStatus,
    Judgment,
    PlaywrightPhase2Result,
    RenderMode,
    ScoutReport,
    SitemapCandidate,
    confidence_label,
    robots_status_label,
)


def _h(value: object) -> str:
    return html_escape("" if value is None else str(value), quote=True)


def _public_text(text: str) -> str:
    replacements = [
        ("anti-bot", "access control"),
        ("Anti-bot", "Access control"),
        ("ANTI-BOT", "ACCESS CONTROL"),
        ("Challenge", "Verification"),
        ("challenge", "verification"),
        ("CHALLENGE", "VERIFICATION"),
    ]
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def _ex(r: ScoutReport) -> dict[str, Any]:
    return r.extra_signals or {}


NON_DATA_API_RULES = [
    (
        re.compile(r"(^|[/_.-])(ad|ads|adservice|advertising|banner|gfp|veta)([/_.-]|$)", re.I),
        "ad_api",
    ),
    (
        re.compile(r"(^|[/_.-])(log|logs|collect|analytics|beacon|pixel|telemetry|metrics|events?)([/_.-]|$)", re.I),
        "tracking_api",
    ),
    (
        re.compile(r"(^|[/_.-])(auth|login|logout|session|oauth|token|csrf)([/_.-]|$)", re.I),
        "auth_api",
    ),
]


def _api_kind(url: str, obj: Any | None = None) -> str:
    explicit = getattr(obj, "api_kind", None) if obj is not None else None
    if explicit:
        return explicit
    text = (url or "").lower()
    for pattern, kind in NON_DATA_API_RULES:
        if pattern.search(text):
            return kind
    return "data_api"


def _api_usable(url: str, obj: Any | None = None) -> bool:
    explicit = getattr(obj, "usable_for_collection", None) if obj is not None else None
    if explicit is not None:
        return bool(explicit)
    return _api_kind(url, obj) == "data_api"


def _data_summary_from_judgment(judgment: Optional[Judgment]) -> dict:
    if not judgment:
        return {}
    for e in judgment.evidence:
        if "winner=" not in e.text:
            continue
        ds = {}
        m = re.search(r"winner='([^']+)'", e.text)
        if m:
            ds["winner"] = m.group(1)
        m = re.search(r"길이 (\d+)", e.text)
        if m:
            ds["array_length"] = int(m.group(1))
        m = re.search(r"샘플 키: \[([^\]]*)\]", e.text)
        if m:
            ds["sample_keys"] = m.group(1)
        return ds
    return {}


def _primary_data_summary(r: ScoutReport) -> dict:
    ex = _ex(r)
    rsc = _rsc_payload_candidates(r)
    if rsc:
        keys = []
        rows = 0
        for item in rsc:
            rows += int(getattr(item, "rows", 0) or 0)
            for key in getattr(item, "keys", []) or []:
                if key not in keys:
                    keys.append(key)
        return {
            "winner": "next_rsc.payload",
            "array_length": rows or None,
            "sample_keys": ", ".join(keys[:12]),
            "source": "profile_phase2_rsc",
        }
    if ex.get("data_summary"):
        return ex["data_summary"]
    phase2 = ex.get("phase2")
    if phase2 and phase2.ok:
        ds = _data_summary_from_judgment(phase2.rendered_judgment)
        if ds:
            ds["source"] = "phase2"
            return ds
    return _data_summary_from_judgment(r.rendering_judgment)


def _phase1_data_summary(r: ScoutReport) -> dict:
    ex = _ex(r)
    if ex.get("data_summary"):
        return ex["data_summary"]
    return _data_summary_from_judgment(r.rendering_judgment)


def _phase2_result(r: ScoutReport) -> Optional[PlaywrightPhase2Result]:
    phase2 = _ex(r).get("phase2")
    return phase2 if isinstance(phase2, PlaywrightPhase2Result) else phase2


def _profile_phase2_result(r: ScoutReport) -> Any | None:
    return _ex(r).get("phase2_profile")


def _rsc_payload_candidates(r: ScoutReport) -> list[Any]:
    value = _ex(r).get("rsc_payload_candidates")
    if value:
        return list(value)
    phase2 = _profile_phase2_result(r)
    if phase2:
        return list(getattr(phase2, "rsc_payload_candidates", None) or [])
    return []


def _browser_observed_apis(r: ScoutReport) -> list[BrowserApiObservation]:
    phase2 = _phase2_result(r)
    if phase2 and phase2.ok:
        return phase2.observed_apis or []
    return []


def _same_target_domain(api_url: str, target_url: str) -> bool:
    api_host = (urlparse(api_url).hostname or "").lower()
    target_host = (urlparse(target_url).hostname or "").lower()
    if not api_host or not target_host:
        return False
    return api_host == target_host or api_host.endswith("." + target_host) or target_host.endswith("." + api_host)


def _valid_gate_apis(r: ScoutReport) -> list[BrowserApiObservation]:
    return [
        api
        for api in _browser_observed_apis(r)
        if api.status is not None
        and 200 <= api.status < 300
        and "json" in (api.content_type or "").lower()
        and _same_target_domain(api.url, r.url)
        and _api_usable(api.url, api)
    ]


def _confirmed_api_heads(r: ScoutReport) -> list[ApiHeadResult]:
    return [
        h
        for h in (_ex(r).get("api_head") or [])
        if getattr(h, "verification", None) == "confirmed" and _api_usable(getattr(h, "url", ""), h)
    ]


def _good_static_api_candidates(r: ScoutReport) -> list:
    rejected = {h.url for h in (_ex(r).get("api_head") or []) if getattr(h, "verification", None) == "rejected"}
    return [
        c
        for c in (_ex(r).get("api_grades") or [])
        if getattr(c, "grade", None) in ("A", "B") and c.url not in rejected and _api_usable(getattr(c, "url", ""), c)
    ]


def _valid_sitemaps(r: ScoutReport) -> list[SitemapCandidate]:
    likely = [s for s in r.sitemap_candidates if s.likely_valid]
    if likely:
        return likely
    return [s for s in r.sitemap_candidates if s.discovered_from == "robots" and s.head_status in (None, 405)]


def _is_phase1_challenge(r: ScoutReport) -> bool:
    return r.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value


def _challenge_provider(r: ScoutReport) -> str:
    bd = _ex(r).get("block_detail") or {}
    return bd.get("provider") or "미식별"


def _challenge_status_text(r: ScoutReport, phase2: Optional[PlaywrightPhase2Result]) -> str:
    if not _is_phase1_challenge(r) and not (phase2 and phase2.challenge_passed is not None):
        return "-"
    provider = _challenge_provider(r)
    if phase2 and phase2.challenge_passed is True:
        return f"{provider} JS verification → 브라우저 자동 통과"
    if phase2 and phase2.challenge_passed is False:
        if phase2.gate_status == GateStatus.NOT_ATTEMPTED.value:
            return "Playwright 미설치 또는 import 실패로 Phase 2 미시도"
        if phase2.gate_status == GateStatus.PHASE2_ERROR.value:
            return "Playwright Phase 2 오류. 브라우저 크래시 또는 타임아웃 추정."
        return "Playwright로도 미통과. CAPTCHA 또는 고급 접근 제어 추정."
    return f"{provider} verification → Phase 2 미실행"


def _choose_best_path(r: ScoutReport) -> dict:
    """효율성 우선 경로. 우선순위: sitemap > api_direct > requests > playwright."""
    profile_phase2 = _profile_phase2_result(r)
    if profile_phase2 and getattr(profile_phase2, "checkpoint_cleared", False):
        if _rsc_payload_candidates(r):
            return {
                "method": BestPath.RSC_PAYLOAD.value,
                "label": "RSC payload",
                "headline": "Profile transport reached Next.js RSC payloads",
                "why": "Phase 2 reached actual HTML with an approved browser profile, and self.__next_f.push payload arrays were found.",
            }
        rendered = getattr(getattr(profile_phase2, "rendered_judgment", None), "value", "") or ""
        if rendered.lower().startswith("ssr_") or rendered == RenderMode.STATIC_HTML.value:
            return {
                "method": BestPath.REQUESTS.value,
                "label": "Requests",
                "headline": "Profile transport reached reusable HTML",
                "why": "Phase 2 reached actual HTML with an approved browser profile and the returned HTML contains data evidence.",
            }
        return {
            "method": BestPath.PLAYWRIGHT.value,
            "label": "Playwright",
            "headline": "Profile transport cleared the boundary",
            "why": "Phase 2 reached actual HTML, but reusable static data evidence was not confirmed. Browser rendering is the safer first collector.",
        }
    phase2 = _phase2_result(r)
    observed = _valid_gate_apis(r)
    if _is_phase1_challenge(r):
        gate_status = phase2.gate_status if phase2 else None
        if phase2 and gate_status == GateStatus.PASSED.value:
            if _valid_gate_apis(r):
                return {
                    "method": BestPath.API_DIRECT.value,
                    "label": "API direct",
                    "headline": "verification 뒤 API 엔드포인트 직접 호출",
                    "why": "브라우저에서 verification이 자동 해소됐고 유효한 same-domain JSON API가 관찰됐습니다. 세션/헤더 조건을 확인한 뒤 API 직접 호출 경로를 우선 검토합니다.",
                }
            return {
                "method": BestPath.PLAYWRIGHT.value,
                "label": "Playwright",
                "headline": "verification 뒤 DOM을 브라우저로 수집",
                "why": "브라우저에서 verification이 자동 해소됐지만 유효 API evidence는 없습니다. 렌더링된 DOM 기반 수집이 우선 경로입니다.",
            }
        return {
            "method": BestPath.MANUAL_REVIEW.value,
            "label": "Manual review",
            "headline": "verification 미통과: 사람 검토 필요",
            "why": "Playwright로도 정상 콘텐츠 확인에 실패했습니다. CAPTCHA, 고급 접근 제어, IP 제한, 세션 요구를 먼저 확인해야 합니다.",
        }

    sitemaps = _valid_sitemaps(r)
    if sitemaps:
        return {
            "method": BestPath.SITEMAP_FIRST.value,
            "label": "Sitemap first",
            "headline": "sitemap으로 URL 목록을 먼저 확보",
            "why": f"{len(sitemaps)}개 sitemap 후보가 유효합니다. 목록 수집 후 상세 페이지를 requests로 확인하는 경로가 가장 싸게 시작됩니다.",
        }

    confirmed = _confirmed_api_heads(r)
    good_static = _good_static_api_candidates(r)
    if observed or confirmed or good_static:
        source = "브라우저에서 실제 XHR/fetch가 관찰됨" if observed else "A/B급 API 후보가 있음"
        return {
            "method": BestPath.API_DIRECT.value,
            "label": "API direct",
            "headline": "API 엔드포인트 직접 호출",
            "why": f"{source}. HTML selector를 긁는 것보다 유지보수 비용이 낮습니다.",
        }

    phase1_has_data = bool(_phase1_data_summary(r))
    if phase2 and phase2.ok and not phase1_has_data:
        return {
            "method": BestPath.PLAYWRIGHT.value,
            "label": "Playwright",
            "headline": "브라우저 렌더링 기반 수집",
            "why": "초기 HTML에는 데이터 구조가 없고 렌더링 후 DOM에서만 데이터가 보입니다. 브라우저 실행을 수집 경로에 포함해야 합니다.",
        }

    value = r.rendering_judgment.value or ""
    rendered_value = phase2.rendered_judgment.value if phase2 and phase2.ok and phase2.rendered_judgment else ""
    html_viable = (
        value.lower().startswith("ssr_")
        or value == RenderMode.STATIC_HTML.value
        or rendered_value.lower().startswith("ssr_")
        or rendered_value == RenderMode.STATIC_HTML.value
    )
    if html_viable:
        return {
            "method": BestPath.REQUESTS.value,
            "label": "Requests",
            "headline": "HTML을 requests로 수집",
            "why": "초기 HTML이나 렌더 후 HTML에 데이터 구조가 보입니다. 브라우저 상시 실행 없이 수집 경로를 설계할 수 있습니다.",
        }

    return {
        "method": BestPath.PLAYWRIGHT.value,
        "label": "Playwright",
        "headline": "브라우저 렌더링 기반 수집",
        "why": "초기 HTML만으로 데이터 위치가 약합니다. 첫 구현은 Playwright로 확인하고, 관찰 API가 생기면 API direct로 낮추는 경로가 좋습니다.",
    }


def _parse_total_count_from_text(text: str) -> Optional[int]:
    patterns = [
        r"(?:전체|totalCount)\s*[\(:：]?\s*([0-9][0-9,]*)\)?",
        r"total_count\s*[\(:：=]?\s*([0-9][0-9,]*)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return int(m.group(1).replace(",", ""))
    return None


def _total_count_from_judgment(judgment: Optional[Judgment]) -> Optional[int]:
    if not judgment:
        return None
    for e in judgment.evidence:
        total = _parse_total_count_from_text(e.text)
        if total is not None:
            return total
    return None


def _total_count_signal(r: ScoutReport) -> dict:
    pg = _ex(r).get("pagination")
    if pg and getattr(pg, "total_count", None):
        return {
            "total_count": pg.total_count,
            "per_page": getattr(pg, "per_page", None) or _phase1_data_summary(r).get("array_length"),
            "source": "pagination",
        }

    phase1_total = _total_count_from_judgment(r.rendering_judgment)
    if phase1_total is not None:
        return {
            "total_count": phase1_total,
            "per_page": _phase1_data_summary(r).get("array_length"),
            "source": "phase1_evidence",
        }

    phase2 = _phase2_result(r)
    if phase2 and phase2.ok:
        phase2_total = _total_count_from_judgment(phase2.rendered_judgment)
        if phase2_total is not None:
            return {
                "total_count": phase2_total,
                "per_page": _data_summary_from_judgment(phase2.rendered_judgment).get("array_length"),
                "source": "phase2_evidence",
            }

    return {}


def _looks_login_required(r: ScoutReport) -> bool:
    hay = " ".join(
        [
            r.url or "",
            r.http.title or "",
            r.http.meta_description or "",
        ]
    ).lower()
    return r.http.status_code == 401 or bool(re.search(r"login|log in|sign in|signin|로그인|계정|account", hay))


def _sample_key_text(r: ScoutReport) -> str:
    ds = _primary_data_summary(r)
    return str(ds.get("sample_keys") or "")


def _looks_like_pii(r: ScoutReport) -> bool:
    keys = _sample_key_text(r).lower()
    pii_markers = [
        "email",
        "e-mail",
        "phone",
        "tel",
        "mobile",
        "address",
        "birth",
        "ssn",
        "passport",
        "customer",
        "member",
        "이메일",
        "전화",
        "휴대",
        "주소",
        "생년",
        "주민",
        "고객",
        "회원",
    ]
    return any(marker in keys for marker in pii_markers)


def _risk_flags(r: ScoutReport) -> list[dict]:
    ex = _ex(r)
    flags = []
    gate_detected = r.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value
    if gate_detected:
        bd = ex.get("block_detail") or {}
        provider = bd.get("provider") or "미식별 verification"
        phase2 = _phase2_result(r)
        if phase2 and phase2.gate_status == GateStatus.PASSED.value:
            flags.append(
                {
                    "level": "medium",
                    "title": "Verification 브라우저 비용",
                    "body": f"{provider} verification이 브라우저에서 자동 해소됐습니다. 세션 유지, 첫 로드 시간, API 재현 조건 확인 비용은 남습니다.",
                }
            )
        elif phase2 and phase2.gate_status == GateStatus.NOT_ATTEMPTED.value:
            flags.append(
                {
                    "level": "high",
                    "title": "Verification 미시도",
                    "body": "Playwright 사용 불가로 Phase 2를 시도하지 못했습니다. 브라우저 설치와 실행 환경을 먼저 확인해야 합니다.",
                }
            )
        elif phase2 and phase2.gate_status == GateStatus.PHASE2_ERROR.value:
            flags.append(
                {
                    "level": "high",
                    "title": "Verification 진단 오류",
                    "body": "Playwright Phase 2가 타임아웃 또는 브라우저 오류로 실패했습니다. 실행 환경과 대기 시간을 확인해야 합니다.",
                }
            )
        elif phase2 and phase2.gate_status == GateStatus.RESTRICTED.value:
            flags.append(
                {
                    "level": "high",
                    "title": "Verification 미통과",
                    "body": "Playwright로도 미통과했습니다. CAPTCHA, 고급 접근 제어, IP 제한, 권한 세션 확인 시간이 필요합니다.",
                }
            )
        else:
            flags.append(
                {
                    "level": "high",
                    "title": "Verification 비용",
                    "body": f"{provider} 감지. 세션 확인, 사람 검토, 브라우저 실행 시간이 필요해 구현 비용이 커집니다.",
                }
            )

    if r.robots.status_code == 429:
        flags.append(
            {
                "level": "medium",
                "title": "robots 확인 비용",
                "body": "robots.txt가 429를 반환했습니다. robots 미존재로 단정하지 말고 재시도, 세션, 허용 경로 확인 시간을 잡아야 합니다.",
            }
        )
    elif r.robots.allowed_for_ua is False:
        flags.append(
            {
                "level": "high",
                "title": "robots 비용",
                "body": "대상 경로가 robots에서 disallow로 보입니다. 클라이언트/운영 승인 단계에서 막힐 수 있어 재작업 시간이 생깁니다.",
            }
        )
    elif r.robots.status_code and 500 <= r.robots.status_code < 600:
        flags.append(
            {
                "level": "medium",
                "title": "robots 재진단",
                "body": "robots.txt가 서버 오류입니다. 정책 확인 전까지 수집 범위 산정이 흔들릴 수 있습니다.",
            }
        )

    if _looks_login_required(r):
        flags.append(
            {
                "level": "medium",
                "title": "Login 비용",
                "body": "로그인/권한 화면 가능성이 있습니다. 세션 보관, 만료 처리, 권한 범위 확인이 추가됩니다.",
            }
        )

    if _looks_like_pii(r):
        flags.append(
            {
                "level": "medium",
                "title": "PII 처리 비용",
                "body": "샘플 키에 개인정보성 필드가 보입니다. 저장 최소화, 마스킹, 보존기간 정책 확인이 필요합니다.",
            }
        )

    op = ex.get("official_paths")
    if op and op.terms_prohibition_flag:
        flags.append(
            {
                "level": "medium",
                "title": "약관 검토 비용",
                "body": "자동수집 금지 문맥이 감지됐습니다. 최종 판단 전 공식 API나 승인 경로 확인 시간이 필요합니다.",
            }
        )

    phase2 = _phase2_result(r)
    if phase2 and phase2.attempted and not phase2.ok:
        flags.append(
            {
                "level": "medium",
                "title": "브라우저 진단 실패",
                "body": "2단계가 실패했습니다. Playwright 설치, 브라우저 실행 권한, 타임아웃을 확인해야 합니다.",
            }
        )

    sel = ex.get("selector_stability")
    if sel and sel.stability == "unstable":
        flags.append(
            {
                "level": "medium",
                "title": "Selector 유지보수 비용",
                "body": "난수 클래스 비율이 높습니다. CSS selector 기반 수집은 변경에 약할 수 있습니다.",
            }
        )

    enc = ex.get("encoding")
    if enc and enc.notes:
        flags.append(
            {
                "level": "low",
                "title": "인코딩 처리 비용",
                "body": "문자 인코딩 주의 신호가 있습니다. 저장 전 UTF-8 정규화 테스트를 잡는 편이 안전합니다.",
            }
        )

    if not flags:
        flags.append(
            {
                "level": "low",
                "title": "뚜렷한 비용 플래그 없음",
                "body": "현재 신호 기준으로 verification, robots 차단, login, PII 비용은 크게 보이지 않습니다.",
            }
        )
    return flags


def _estimated_work(r: ScoutReport, best: dict) -> dict:
    method = best["method"]
    score = {
        BestPath.SITEMAP_FIRST.value: 1,
        BestPath.API_DIRECT.value: 1,
        BestPath.RSC_PAYLOAD.value: 1,
        BestPath.REQUESTS.value: 2,
        BestPath.PLAYWRIGHT.value: 3,
        BestPath.MANUAL_REVIEW.value: 5,
    }.get(method, 2)
    reasons = [best["label"]]
    for flag in _risk_flags(r):
        if flag["level"] == "high":
            score += 2
            reasons.append(flag["title"])
        elif flag["level"] == "medium":
            score += 1
            reasons.append(flag["title"])

    if score <= 2:
        difficulty = "Low"
        tone = "낮음"
    elif score <= 4:
        difficulty = "Medium"
        tone = "중간"
    else:
        difficulty = "High"
        tone = "높음"

    total_signal = _total_count_signal(r)
    if total_signal.get("total_count"):
        try:
            import signals_pro as _sp

            time_text = _sp.estimate_collection_time(
                total_signal["total_count"], total_signal.get("per_page"), r.delay_used
            )
        except Exception:
            time_text = f"전체 {total_signal['total_count']:,}개. delay {r.delay_used:g}초 기준 재계산 필요"
    elif method == BestPath.PLAYWRIGHT.value:
        time_text = "규모 미상. 브라우저 첫 로드 + networkidle 비용을 페이지마다 반영해야 함"
    elif method == BestPath.API_DIRECT.value:
        time_text = "규모 미상. API 응답의 totalCount/perPage 확인 후 산정"
    else:
        time_text = "규모 미상. 페이지네이션 또는 sitemap URL 수 확인 후 산정"

    return {
        "difficulty": difficulty,
        "tone": tone,
        "score": score,
        "time": time_text,
        "reasons": reasons[:6],
    }


def _pagination_text(r: ScoutReport) -> str:
    pg = _ex(r).get("pagination")
    total_signal = _total_count_signal(r)
    if not pg and not total_signal:
        return "페이지네이션 신호 없음"
    parts = []
    if total_signal.get("total_count"):
        parts.append(f"총 {total_signal['total_count']:,}개")
    per_page = total_signal.get("per_page")
    if not per_page and pg:
        per_page = pg.per_page
    if per_page:
        parts.append(f"per page {per_page}")
    if pg and pg.has_more:
        parts.append("hasMore")
    if pg and pg.next_cursor:
        parts.append("nextCursor")
    if pg and pg.kinds:
        parts.append(", ".join(pg.kinds))
    return " / ".join(parts) if parts else "페이지네이션 신호 약함"


def _evidence_details(judgment: Optional[Judgment], title: str) -> str:
    if not judgment or not judgment.evidence:
        return ""
    items = "\n".join(
        f'<li>{_h(e.text)} <span class="muted">strength {e.strength:g}, {_h(e.kind)}</span></li>'
        for e in judgment.evidence
    )
    return (
        f'<details class="evidence"><summary>{_h(title)} '
        f"({len(judgment.evidence)}개)</summary><ul>{items}</ul></details>"
    )


def _grade_badge(text: str, cls: str = "") -> str:
    cls_attr = f" {cls}" if cls else ""
    return f'<span class="badge{cls_attr}">{_h(text)}</span>'


def _llm_object_details(title: str, obj: object) -> str:
    if obj is None:
        return ""
    items = "\n".join(
        f"<li><strong>{_h(key)}</strong>: {_h(value)}</li>" for key, value in obj.__dict__.items() if value is not None
    )
    return f"""
    <details>
      <summary>{_h(title)}</summary>
      <ul>{items}</ul>
    </details>"""


def _llm_section(r: ScoutReport) -> str:
    llm = getattr(r, "llm_interpretation", None)
    if llm is None:
        return ""
    status = llm.error or "ok"
    brief = llm.brief or "LLM 해석 결과가 저장되었습니다."
    token_bits = []
    if llm.total_input_tokens is not None:
        token_bits.append(f"input {llm.total_input_tokens}")
    if llm.total_output_tokens is not None:
        token_bits.append(f"output {llm.total_output_tokens}")
    if llm.cost_estimate_usd is not None:
        token_bits.append(f"${llm.cost_estimate_usd:.6f}")
    token_text = " · ".join(token_bits) or "-"
    details = "\n".join(
        [
            _llm_object_details("Data type", llm.data_type),
            _llm_object_details("Strategy", llm.strategy),
            _llm_object_details("Gate", llm.gate),
            _llm_object_details("Terms", llm.terms),
        ]
    )
    return f"""
  <section id=\"llm-interpretation\" class=\"section\">
    <h2>Executive Brief</h2>
    <p>{_h(brief)}</p>
    <div class=\"metrics\">
      <div><span>LLM 상태</span><strong>{_h(status)}</strong></div>
      <div><span>모델</span><strong>{_h(llm.model_used or "-")}</strong></div>
      <div><span>tokens/cost</span><strong>{_h(token_text)}</strong></div>
    </div>
    {details}
  </section>"""


def _protocol_section(r: ScoutReport) -> str:
    protocol = getattr(r, "protocol", None)
    if protocol is None:
        return ""
    protocol_json = json.dumps(protocol.to_dict(), ensure_ascii=False, indent=2)
    prompt_note = '<p class="muted">agent_prompt 포함</p>' if protocol.agent_prompt else ""
    return f"""
  <section id=\"execution-protocol\" class=\"section\">
    <h2>Execution Protocol</h2>
    <div class=\"metrics\">
      <div><span>Best Path</span><strong>{_h(protocol.best_path)}</strong></div>
      <div><span>Risk</span><strong>{_h(protocol.pre_check.risk_level)}</strong></div>
      <div><span>Source</span><strong>{_h(protocol.collection_plan.source if protocol.collection_plan else "-")}</strong></div>
      <div><span>Wait</span><strong>{_h(protocol.collection_plan.wait_condition if protocol.collection_plan else "-")}</strong></div>
    </div>
    {prompt_note}
    <details>
      <summary>Protocol JSON</summary>
      <pre><code>{_h(protocol_json)}</code></pre>
    </details>
  </section>"""


def format_html_report(r: ScoutReport) -> str:
    """v0.5 HTML 리포트.

    텍스트 리포트는 유지하고, HTML은 효율성 중심 요약을 먼저 배치한다.
    confidence/evidence는 접을 수 있는 details에 넣어 근거가 요약을 밀어내지 않게 한다.
    """
    best = _choose_best_path(r)
    work = _estimated_work(r, best)
    data = _primary_data_summary(r)
    risks = _risk_flags(r)
    phase2 = _phase2_result(r)
    observed = _browser_observed_apis(r)
    usable_observed = _valid_gate_apis(r)
    confirmed = _confirmed_api_heads(r)
    static_apis = _good_static_api_candidates(r)
    llm_html = _llm_section(r)
    protocol_html = _protocol_section(r)
    best_path_trace = getattr(getattr(r, "protocol", None), "best_path_trace", None) or [best["why"]]
    best_path_trace_html = "\n".join(f"<li>{_h(item)}</li>" for item in best_path_trace)

    risk_items = "\n".join(
        f'<li class="risk {_h(flag["level"])}"><strong>{_h(flag["title"])}</strong><span>{_h(flag["body"])}</span></li>'
        for flag in risks
    )

    sitemap_items = (
        "\n".join(
            f'<li>{_h(sm.url)} <span class="muted">{_h(sm.discovered_from)}, '
            f"HTTP {_h(sm.head_status)}"
            f"{' · ' + _h(sm.head_content_type) if sm.head_content_type else ''}"
            f"{' · ' + _h(sm.validation_reason) if sm.validation_reason else ''}</span></li>"
            for sm in _valid_sitemaps(r)[:5]
        )
        or '<li class="muted">유효 sitemap 후보 없음</li>'
    )

    api_items = []
    for api in observed[:8]:
        status = api.status if api.status is not None else "ERR"
        kind = _api_kind(api.url, api)
        cls = "good" if _api_usable(api.url, api) else ""
        api_items.append(
            f"<li>{_grade_badge(kind, cls)} {_h(api.method)} {_h(status)} "
            f'{_h(api.url)} <span class="muted">{_h(api.content_type or "-")}</span></li>'
        )
    for h in confirmed[:5]:
        api_items.append(
            f"<li>{_grade_badge(_api_kind(h.url, h), 'good')} HEAD confirmed "
            f'{_h(h.url)} <span class="muted">{_h(h.content_type or "-")}</span></li>'
        )
    for c in static_apis[:5]:
        api_items.append(
            f"<li>{_grade_badge(getattr(c, 'api_kind', getattr(c, 'grade', '?')), 'good')} {_h(getattr(c, 'url', ''))} "
            f'<span class="muted">{_h(getattr(c, "reason", ""))}</span></li>'
        )
    api_list = "\n".join(api_items) or '<li class="muted">API 후보 없음</li>'
    rsc_candidates = _rsc_payload_candidates(r)
    rsc_items = (
        "\n".join(
            f'<li>{_h(getattr(item, "classification", "rsc_payload"))} '
            f'<span class="muted">{_h(getattr(item, "rows", 0))} rows; '
            f'keys: {_h(", ".join((getattr(item, "keys", None) or [])[:8]))}</span></li>'
            for item in rsc_candidates[:8]
        )
        or '<li class="muted">RSC payload candidates not found</li>'
    )

    data_source = "Phase 2 rendered HTML" if data.get("source") == "phase2" else "Phase 1 HTML"
    if data.get("source") == "profile_phase2_rsc":
        data_source = "Profile Phase 2 RSC payload"
    sample_keys = data.get("sample_keys") or "-"
    data_location = (
        f"배열 '{_h(data.get('winner', '?'))}' / 길이 {_h(data.get('array_length', '?'))}"
        if data
        else "구조화 배열 미발견"
    )

    phase1_frameworks = (
        "\n".join(f'<li>{_h(fw.label)} <span class="muted">{fw.match_count}회</span></li>' for fw in r.frameworks)
        or '<li class="muted">발견 안 됨</li>'
    )

    phase2_html = ""
    if phase2:
        challenge_metric = ""
        if _is_phase1_challenge(r) or phase2.challenge_passed is not None:
            challenge_metric = (
                f"<div><span>challenge</span><strong>{_h(_challenge_status_text(r, phase2))}</strong></div>"
            )
        if phase2.ok:
            phase2_frameworks = (
                "\n".join(
                    f'<li>{_h(fw.label)} <span class="muted">{fw.match_count}회</span></li>'
                    for fw in phase2.rendered_frameworks
                )
                or '<li class="muted">발견 안 됨</li>'
            )
            if phase2.challenge_passed is True and usable_observed:
                phase2_conclusion = (
                    "<p><strong>→</strong> challenge 뒤에 데이터/API가 확인됨. "
                    "API 직접 호출 가능성을 우선 검토하세요.</p>"
                )
            elif phase2.challenge_passed is True:
                phase2_conclusion = (
                    "<p><strong>→</strong> challenge 뒤에 데이터가 확인됨. "
                    "관찰 API가 없으므로 Playwright DOM 수집 경로가 우선입니다.</p>"
                )
            else:
                phase2_conclusion = ""
            phase2_html = f"""
<section id=\"phase2\" class=\"section\">
  <h2>Phase 2 상세</h2>
  <div class=\"metrics\">
    <div><span>상태</span><strong>완료</strong></div>
    {challenge_metric}
    <div><span>HTTP</span><strong>{_h(phase2.status_code or "-")}</strong></div>
    <div><span>렌더 HTML</span><strong>{_h(phase2.rendered_html_length or 0)} bytes</strong></div>
    <div><span>관찰 API</span><strong>{len(observed)}</strong></div>
    <div><span>쿠키</span><strong>{len(phase2.cookies)}</strong></div>
  </div>
  <p class=\"muted\">Rendered URL: {_h(phase2.rendered_url or r.url)}</p>
  <p><strong>렌더 후 판정:</strong> {_h(phase2.rendered_judgment.value if phase2.rendered_judgment else "-")}
     {_grade_badge(confidence_label(phase2.rendered_judgment.confidence), "confidence") if phase2.rendered_judgment else ""}</p>
  {_evidence_details(phase2.rendered_judgment, "Phase 2 evidence")}
  <h3>Framework markers</h3>
  <ul>{phase2_frameworks}</ul>
  <h3>XHR/fetch</h3>
  <ul>{api_list}</ul>
  {phase2_conclusion}
</section>"""
        else:
            failure_followup = (
                "1단계 challenge 결과를 유지하세요." if _is_phase1_challenge(r) else "1단계 결과만으로 판단하세요."
            )
            phase2_html = f"""
<section id=\"phase2\" class=\"section\">
  <h2>Phase 2 상세</h2>
  <div class=\"metrics\">
    <div><span>상태</span><strong>실패</strong></div>
    {challenge_metric}
    <div><span>HTTP</span><strong>{_h(phase2.status_code or "-")}</strong></div>
    <div><span>렌더 HTML</span><strong>{_h(phase2.rendered_html_length or 0)} bytes</strong></div>
  </div>
  <p class=\"muted\">{_h(phase2.error)} {_h(failure_followup)}</p>
</section>"""

    html = f"""<!doctype html>
<html lang=\"ko\">
<head>
  <meta charset=\"utf-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
  <title>Crawl Scout HTML Report</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f7f8fa;
      --text: #17202a;
      --muted: #667085;
      --line: #d7dde5;
      --panel: #ffffff;
      --accent: #0f766e;
      --good: #10743f;
      --warn: #a15c00;
      --bad: #b42318;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
    }}
    main {{ max-width: 1120px; margin: 0 auto; padding: 28px 20px 48px; }}
    header {{ margin-bottom: 22px; }}
    h1 {{ margin: 0 0 6px; font-size: 30px; font-weight: 720; letter-spacing: 0; }}
    h2 {{ margin: 0 0 14px; font-size: 20px; letter-spacing: 0; }}
    h3 {{ margin: 18px 0 8px; font-size: 15px; letter-spacing: 0; }}
    p {{ margin: 8px 0; }}
    ul {{ margin: 8px 0 0; padding-left: 20px; }}
    li {{ margin: 5px 0; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.92em; }}
    .section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 18px;
      margin: 14px 0;
    }}
    .summary {{
      display: grid;
      grid-template-columns: minmax(0, 1.4fr) minmax(240px, 0.8fr);
      gap: 14px;
      align-items: start;
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 10px;
      margin: 10px 0;
    }}
    .metrics div {{
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px;
      min-height: 66px;
      background: #fbfcfd;
    }}
    .metrics span {{ display: block; color: var(--muted); font-size: 13px; }}
    .metrics strong {{ display: block; margin-top: 4px; font-size: 17px; overflow-wrap: anywhere; }}
    .badge {{
      display: inline-block;
      border: 1px solid var(--line);
      border-radius: 999px;
      padding: 2px 8px;
      margin-left: 4px;
      font-size: 12px;
      font-weight: 650;
      color: var(--text);
      background: #f2f5f8;
      vertical-align: middle;
    }}
    .badge.good {{ color: var(--good); border-color: #b7e4c7; background: #ecfdf3; }}
    .badge.confidence {{ color: var(--accent); border-color: #99d7d0; background: #ecfdfa; }}
    .muted {{ color: var(--muted); }}
    pre {{
      overflow-x: auto;
      white-space: pre;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      background: #101828;
      color: #f9fafb;
    }}
    .risk {{
      list-style: none;
      border-left: 4px solid var(--line);
      padding: 8px 10px;
      margin: 8px 0;
      background: #fbfcfd;
    }}
    .risk strong {{ display: block; }}
    .risk.high {{ border-left-color: var(--bad); }}
    .risk.medium {{ border-left-color: var(--warn); }}
    .risk.low {{ border-left-color: var(--accent); }}
    details {{
      border-top: 1px solid var(--line);
      margin-top: 12px;
      padding-top: 10px;
    }}
    summary {{ cursor: pointer; font-weight: 650; }}
    a {{ color: var(--accent); overflow-wrap: anywhere; }}
    @media (max-width: 760px) {{
      main {{ padding: 20px 12px 36px; }}
      .summary {{ grid-template-columns: 1fr; }}
      h1 {{ font-size: 24px; }}
    }}
  </style>
</head>
<body>
<main>
  <header>
    <h1>Crawl Scout Report</h1>
    <p class=\"muted\">{_h(r.url)} · {_h(r.timestamp)} · UA {_h(r.diagnostic_ua)}</p>
  </header>
  {llm_html}
  {protocol_html}

  <section id=\"best-path\" class=\"section summary\">
    <div>
      <h2>Best Path</h2>
      <p>{_grade_badge(best["label"], "good")} <strong>{_h(best["headline"])}</strong></p>
      <p>{_h(best["why"])}</p>
      <details>
        <summary>Best Path Trace</summary>
        <ol>{best_path_trace_html}</ol>
      </details>
    </div>
    <div class=\"metrics\">
      <div><span>권장 방식</span><strong>{_h(best["method"])}</strong></div>
      <div><span>confidence</span><strong>{_h(confidence_label(r.rendering_judgment.confidence))}</strong></div>
    </div>
  </section>

  <section id=\"estimated-work\" class=\"section\">
    <h2>Estimated Work</h2>
    <div class=\"metrics\">
      <div><span>난이도</span><strong>{_h(work["tone"])} ({_h(work["difficulty"])})</strong></div>
      <div><span>수집 시간</span><strong>{_h(work["time"])}</strong></div>
      <div><span>주요 변수</span><strong>{_h(", ".join(work["reasons"]))}</strong></div>
    </div>
  </section>

  <section id=\"data-map\" class=\"section\">
    <h2>Data Map</h2>
    <div class=\"metrics\">
      <div><span>데이터 위치</span><strong>{data_location}</strong></div>
      <div><span>샘플 키</span><strong>{_h(sample_keys)}</strong></div>
      <div><span>페이지네이션</span><strong>{_h(_pagination_text(r))}</strong></div>
      <div><span>근거 소스</span><strong>{_h(data_source)}</strong></div>
    </div>
    <h3>Sitemap</h3>
    <ul>{sitemap_items}</ul>
    <h3>API candidates</h3>
    <ul>{api_list}</ul>
    <h3>RSC payload candidates</h3>
    <ul>{rsc_items}</ul>
  </section>

  <section id=\"blockers-risks\" class=\"section\">
    <h2>Blockers &amp; Risks</h2>
    <p class=\"muted\">허용/윤리 신호는 금지 선언이 아니라 비용과 일정 변수로 표시합니다.</p>
    <ul>{risk_items}</ul>
  </section>

  <section id=\"phase1\" class=\"section\">
    <h2>Phase 1 상세</h2>
    <div class=\"metrics\">
      <div><span>HTTP</span><strong>{_h(r.http.status_code)} / {_h(r.http.content_type or "-")}</strong></div>
      <div><span>크기</span><strong>{r.http.content_length:,} bytes</strong></div>
      <div><span>응답 시간</span><strong>{_h(r.http.elapsed_ms)}ms</strong></div>
      <div><span>렌더링</span><strong>{_h(r.rendering_judgment.value)}</strong></div>
    </div>
    <p><strong>title:</strong> {_h(r.http.title or "-")}</p>
    <p><strong>robots:</strong> {_h(robots_status_label(r.robots))}</p>
    {_evidence_details(r.rendering_judgment, "Phase 1 evidence")}
    <h3>Framework markers</h3>
    <ul>{phase1_frameworks}</ul>
  </section>
  {phase2_html}
</main>
</body>
</html>"""
    return _public_text(html)
