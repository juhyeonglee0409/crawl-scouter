"""Challenge, anti-bot, Unknown Mitigation, and visible-content signals."""

from __future__ import annotations

import re
from typing import Any, Optional

from schemas import (
    MEDIUM,
    STRONG,
    WEAK,
    Evidence,
    GateSignal,
    HtmlContentProfile,
    HttpProbe,
)

ACCESS_CONTROL_SIGNATURES: list[dict[str, Any]] = [
    {
        "name": "Cloudflare",
        "headers": [
            ("cf-mitigated", "challenge", STRONG),
            ("server", "cloudflare", MEDIUM),
            ("cf-ray", None, MEDIUM),
        ],
        "cookies": ["__cf_bm", "cf_clearance"],
        "body": [("just a moment", MEDIUM), ("ray id", WEAK), ("checking your browser", MEDIUM)],
    },
    {
        "name": "DataDome",
        "headers": [
            ("x-datadome", None, STRONG),
            ("x-datadome-cid", None, STRONG),
        ],
        "cookies": ["datadome"],
        "body": [("dd.js", MEDIUM), ("captcha-display", MEDIUM)],
    },
    {
        "name": "Vercel",
        "headers": [("x-vercel-mitigated", None, STRONG)],
        "cookies": [],
        "body": [("security checkpoint", MEDIUM)],
    },
    {
        "name": "Akamai",
        "headers": [("x-akamai-transformed", None, MEDIUM)],
        "cookies": ["_abck", "ak_bmsc"],
        "body": [],
    },
    {
        "name": "PerimeterX",
        "headers": [],
        "cookies": ["_pxhd", "_pxvid", "_px3"],
        "body": [("px-captcha", MEDIUM), ("perimeterx", MEDIUM)],
    },
    {
        "name": "Kasada",
        "headers": [("x-kpsdk-ct", None, STRONG), ("x-kpsdk-cd", None, STRONG)],
        "cookies": [],
        "body": [],
    },
    {
        "name": "Imperva",
        "headers": [("x-iinfo", None, MEDIUM)],
        "cookies": ["incap_ses_", "visid_incap_", "_incapsula_"],
        "body": [("_incapsula_", MEDIUM)],
    },
]

STRONG_PROVIDER_SIGNALS = {
    "header:cf-mitigated",
    "header:x-datadome",
    "header:x-datadome-cid",
    "header:x-vercel-mitigated",
    "header:x-kpsdk-ct",
    "header:x-kpsdk-cd",
}

GATE_STATUS_CODES = {403, 429}

GATE_BODY_SIGNATURES = [
    "security checkpoint",
    "just a moment",
    "ray id",
    "checking your browser",
    "enable javascript and cookies",
]

_NOISE_CONTENT_RE = re.compile(
    r"\b(nav|menu|breadcrumb|pagination|pager|footer|header|sidebar|aside|"
    r"button|btn|icon|logo|social|share|cookie|consent|modal|popup)\b",
    re.I,
)
_SEMANTIC_CONTENT_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "article", "section"}
_DIV_SPAN_CONTENT_TAGS = {"div", "span"}


def _has_strong_provider_signal(signals: list[str]) -> bool:
    return any(sig in STRONG_PROVIDER_SIGNALS for sig in signals)


def _extract_cookies_from_headers(headers: dict) -> list[str]:
    """Set-Cookie 헤더에서 쿠키 이름 추출. dict라 마지막 값만 남을 수 있음(알려진 한계)."""
    cookies = []
    for key, val in headers.items():
        if key.lower() == "set-cookie":
            name = val.split("=", 1)[0].strip()
            if name:
                cookies.append(name.lower())
    return cookies


def detect_access_control_provider(headers: dict, html: str) -> tuple[Optional[str], list[str], float]:
    """제공자 시그니처 매칭. 반환: (provider_name, matched_signals, best_strength).

    판정: STRONG 하나 → 확정 / MEDIUM 둘 이상 → 확정 / 그 외 → None.
    """
    headers_lower = {k.lower(): v.lower() for k, v in headers.items()}
    cookie_names = _extract_cookies_from_headers(headers)
    body_lower = (html or "")[:10000].lower()

    best_provider = None
    best_score = 0.0
    best_signals = []

    for prov in ACCESS_CONTROL_SIGNATURES:
        signals = []
        has_strong = False
        medium_count = 0

        # 헤더 체크
        for h_key, h_val, strength in prov["headers"]:
            header_val = headers_lower.get(h_key)
            if header_val is not None:
                if h_val is None or h_val in header_val:
                    signals.append(f"header:{h_key}")
                    if strength >= STRONG:
                        has_strong = True
                    elif strength >= MEDIUM:
                        medium_count += 1

        # 쿠키 체크
        for c_pattern in prov["cookies"]:
            if any(c_pattern.lower() in cn for cn in cookie_names):
                signals.append(f"cookie:{c_pattern}")
                medium_count += 1

        # 본문 체크
        for b_text, strength in prov["body"]:
            if b_text in body_lower:
                signals.append(f"body:{b_text}")
                if strength >= STRONG:
                    has_strong = True
                elif strength >= MEDIUM:
                    medium_count += 1

        # 판정: STRONG 1개 또는 MEDIUM 2개 이상
        if has_strong or medium_count >= 2:
            score = (1.0 if has_strong else 0.0) + medium_count * 0.3
            if score > best_score:
                best_score = score
                best_provider = prov["name"]
                best_signals = signals

    return best_provider, best_signals, best_score


def detect_unknown_mitigation(http: HttpProbe, html: str, provider_identified: bool) -> tuple[bool, list[str]]:
    """Unknown Mitigation — 제공자 미식별 + 차단 신호 조합 (AND).

    §3.3: 필수(403/429) AND 보조(본문이상/redirect이상) 중 하나 이상.
    tarpit 단독 → 분류 안 함.
    """
    if provider_identified:
        return False, []
    if http.status_code not in GATE_STATUS_CODES:
        return False, []

    secondary = []
    body = html or ""

    # (a) 본문 비정상 — 너무 작거나 텍스트 콘텐츠 없음(JS-only)
    if http.content_length < 2000:
        secondary.append(f"본문 비정상 ({http.content_length}B < 2KB)")
    elif len(re.findall(r"<(p|h[1-6]|li|td|article)\b", body, re.I)) < 2:
        secondary.append("본문 JS-only (텍스트 콘텐츠 요소 부재)")

    # (c) 비정상 redirect 체인
    if len(http.redirect_chain) > 3:
        secondary.append(f"비정상 redirect ({len(http.redirect_chain)}회)")

    return bool(secondary), secondary


def detect_gate(http: HttpProbe, html: str, title: Optional[str]) -> GateSignal:
    """§3.3 차단 감지 — 제공자 식별 + Unknown Mitigation 포함.

    1단계: 제공자 시그니처 매칭 → 식별되면 차단 확정 + 제공자 표시
    2단계: 기존 v0.1 게이트 (403/429 + 본문 시그니처) → 범용 감지
    3단계: Unknown Mitigation AND 조건 → 제공자 미식별 + 403/429 + 보조 신호
    """
    ev = []
    blocked = False
    reasons = []
    provider = None
    is_unknown = False
    provider_signals = []

    # 1단계: 제공자 식별
    prov_name, prov_signals, _ = detect_access_control_provider(http.response_headers, html)
    provider_is_strong = _has_strong_provider_signal(prov_signals)
    if prov_name:
        provider = prov_name
        provider_signals = prov_signals
        if provider_is_strong:
            blocked = True
            reasons.append(f"{prov_name} 감지")
            ev.append(
                Evidence(f"access control 제공자 {prov_name} 식별 ({', '.join(prov_signals)})", STRONG, "required")
            )

    # 2단계: v0.1 호환 게이트 (제공자와 무관하게)
    if http.status_code in GATE_STATUS_CODES:
        if not blocked:
            blocked = True
        reasons.append(f"HTTP {http.status_code}")
        ev.append(Evidence(f"차단 status HTTP {http.status_code}", STRONG, "required"))

    haystack = f"{title or ''}\n{(html or '')[:5000]}".lower()
    for sig in GATE_BODY_SIGNATURES:
        if sig in haystack:
            if not blocked:
                blocked = True
            reasons.append(f'본문 시그니처 "{sig}"')
            ev.append(Evidence(f'본문에 verification 시그니처 "{sig}" 발견', STRONG, "required"))
            break

    # 약한 CDN/access control provider 흔적은 verification status/body와 함께 있을 때만
    # 차단 근거로 보탠다. server: cloudflare + cf-ray 같은 정상 CDN 응답 오탐 방지.
    if provider and blocked and not provider_is_strong:
        reasons.insert(0, f"{provider} 감지")
        ev.insert(
            0, Evidence(f"access control/CDN 제공자 {provider} 신호 ({', '.join(provider_signals)})", MEDIUM, "bonus")
        )

    # 3단계: Unknown Mitigation (제공자 미식별 + 차단 status + 보조 신호)
    is_unknown, unknown_reasons = detect_unknown_mitigation(http, html, provider is not None)
    if is_unknown:
        blocked = True
        is_unknown = True
        reasons.append("Unknown Mitigation")
        ev.append(
            Evidence(f"Unknown Mitigation: {http.status_code} AND {', '.join(unknown_reasons)}", MEDIUM, "required")
        )

    return GateSignal(
        blocked,
        " + ".join(reasons) if reasons else "",
        ev,
        provider=provider,
        is_unknown_mitigation=is_unknown,
        provider_signals=provider_signals,
    )


def _compact_visible_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _node_noise_text(node: Any) -> str:
    attrs = getattr(node, "attributes", {}) or {}
    parts = [getattr(node, "tag", "") or ""]
    for key in ("id", "class", "role", "aria-label"):
        val = attrs.get(key)
        if val:
            parts.append(str(val))
    return " ".join(parts)


def _is_noise_content_node(node: Any) -> bool:
    cur = node
    for _ in range(5):
        if cur is None:
            break
        tag = (getattr(cur, "tag", "") or "").lower()
        if tag in {"nav", "header", "footer", "aside", "button"}:
            return True
        if _NOISE_CONTENT_RE.search(_node_noise_text(cur)):
            return True
        cur = getattr(cur, "parent", None)
    return False


def analyze_html_content_profile(html: str) -> HtmlContentProfile:
    """구조 데이터가 없을 때 STATIC/CSR 경계에 쓰는 보이는 콘텐츠 프로필."""
    html = html or ""
    script_bodies = re.findall(r"<script\b[^>]*>(.*?)</script\s*>", html, re.I | re.S)
    script_src_count = len(re.findall(r"<script\b[^>]*\bsrc\s*=", html, re.I))
    script_chars = sum(len(s) for s in script_bodies) + script_src_count * 500
    script_count = len(script_bodies) + script_src_count
    has_app_root = bool(
        re.search(r"\bid\s*=\s*['\"](?:root|app|__next|nuxt|svelte|mount|application)['\"]", html, re.I)
    )

    try:
        from selectolax.parser import HTMLParser

        tree = HTMLParser(html)
        for node in tree.css("script,style,noscript,template,svg"):
            node.decompose()
        root = tree.body or tree.root
        visible = _compact_visible_text(root.text(deep=True, strip=True) if root else "")

        semantic = 0
        div_span = 0
        selector = "p,h1,h2,h3,h4,h5,h6,li,td,article,section,div,span"
        for node in root.css(selector) if root else []:
            tag = (node.tag or "").lower()
            if tag not in _SEMANTIC_CONTENT_TAGS and tag not in _DIV_SPAN_CONTENT_TAGS:
                continue
            if _is_noise_content_node(node):
                continue
            direct = _compact_visible_text(node.text(deep=False, strip=True))
            deep = _compact_visible_text(node.text(deep=True, strip=True))
            if tag in _SEMANTIC_CONTENT_TAGS:
                if len(direct or deep) >= 3:
                    semantic += 1
            elif tag in _DIV_SPAN_CONTENT_TAGS:
                # div/span은 레이아웃 노이즈가 많아서 짧은 라벨은 콘텐츠로 세지 않는다.
                if len(direct) >= 20:
                    div_span += 1

        return HtmlContentProfile(
            visible_text_chars=len(visible),
            meaningful_nodes=semantic + div_span,
            semantic_nodes=semantic,
            div_span_nodes=div_span,
            script_chars=script_chars,
            script_count=script_count,
            has_app_root=has_app_root,
        )
    except Exception:
        no_script = re.sub(r"<(script|style|noscript|template)\b[^>]*>.*?</\1\s*>", " ", html, flags=re.I | re.S)
        visible = _compact_visible_text(re.sub(r"<[^>]+>", " ", no_script))
        semantic = len(re.findall(r"<(p|h[1-6]|li|td|article|section)\b", no_script, re.I))
        div_span = sum(
            1
            for text in re.findall(r"<(?:div|span)\b[^>]*>([^<]{20,})", no_script, re.I)
            if len(_compact_visible_text(text)) >= 20
        )
        return HtmlContentProfile(
            visible_text_chars=len(visible),
            meaningful_nodes=semantic + div_span,
            semantic_nodes=semantic,
            div_span_nodes=div_span,
            script_chars=script_chars,
            script_count=script_count,
            has_app_root=has_app_root,
        )


def _looks_like_js_shell(profile: HtmlContentProfile, body_size: int) -> bool:
    script_heavy = (
        profile.script_count >= 2
        or profile.script_chars >= 1500
        or (body_size > 0 and profile.script_chars / max(body_size, 1) >= 0.35)
        or profile.has_app_root
    )
    return script_heavy and profile.visible_text_chars < 300 and profile.meaningful_nodes < 8
