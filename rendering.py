"""Framework marker detection and SSR/CSR judgment."""

from __future__ import annotations

import re

from detection import _looks_like_js_shell, analyze_html_content_profile, detect_gate
from schemas import (
    MEDIUM,
    STRONG,
    WEAK,
    DataLocation,
    Evidence,
    FrameworkDetection,
    HttpProbe,
    Judgment,
    RenderMode,
    compute_confidence,
)

FRAMEWORK_MARKERS = [
    # (location_enum, regex, label, strength)
    (
        DataLocation.NEXT_FLIGHT,
        re.compile(r"self\.__next_f\.push"),
        "Next.js __next_f (Server Components flight)",
        STRONG,
    ),
    (
        DataLocation.NEXT_DATA,
        re.compile(r'<script\s+id=["\']__NEXT_DATA__["\']'),
        "Next.js __NEXT_DATA__ (Pages Router)",
        STRONG,
    ),
    (DataLocation.NUXT, re.compile(r"window\.__NUXT__\s*="), "Nuxt __NUXT__", STRONG),
    (DataLocation.SVELTEKIT, re.compile(r"__sveltekit_|/__data\.json"), "SvelteKit data marker", STRONG),
    (DataLocation.SCRIPT_JSON, re.compile(r"window\.__INITIAL_STATE__\s*="), "React __INITIAL_STATE__", STRONG),
    (
        DataLocation.JSON_LD,
        re.compile(r'<script[^>]+type=["\']application/ld\+json["\']'),
        "JSON-LD structured data",
        MEDIUM,
    ),
]


def detect_frameworks(html: str) -> list[FrameworkDetection]:
    """v0.1 — 마커 패턴 매칭만. 데이터 배열 분석은 v0.2."""
    if not html:
        return []
    found = []
    for loc, regex, label, strength in FRAMEWORK_MARKERS:
        matches = regex.findall(html)
        if matches:
            found.append(FrameworkDetection(loc, label, strength, len(matches)))
    return found


def judge_rendering_v01(html: str, http: HttpProbe, frameworks: list[FrameworkDetection]) -> Judgment:
    """렌더링 판정.

    v0.1 → v0.2 통합:
      - 프레임워크 마커 없음: STATIC_HTML / CSR / UNKNOWN
      - 마커 있음 + 데이터 배열 발견(winner): SSR_HYDRATED + 배열 메타
      - 마커 있음 + 데이터 배열 강등: HYDRATION_NO_DATA (마커는 있으나 데이터 없음)

    SSR_FULL vs SSR_PARTIAL 가르기는 보조 신호(hasMore/nextCursor/totalCount 매칭)가
    필요하므로 다음 조각으로 미룸. v0.2 연결 단계에선 SSR_HYDRATED(구체 분류 보류)까지.
    배열 메타(winner·점수·길이·샘플 키)는 evidence로 노출 — 사람이 판단 가능.
    """
    # §3.3 차단 게이트 — 정상 응답이 아니면 렌더링을 판정하지 않는다.
    # 차단 페이지를 static_html 등으로 오판하는 것을 막기 위함(명세 §5 "침묵하지 않음").
    block = detect_gate(http, html, http.title)
    if block.access_restricted:
        return Judgment(
            value=RenderMode.VERIFICATION_GATE.value,
            confidence=compute_confidence(True, block.evidence),
            evidence=block.evidence,
        )

    evidence = []

    # body 크기·HTML 콘텐츠 평가
    body_size = http.content_length
    content_profile = analyze_html_content_profile(html or "")
    text_body_density = content_profile.meaningful_nodes

    if frameworks:
        # 마커 발견 → v0.2 데이터 배열 분석 실행
        for fw in frameworks:
            evidence.append(Evidence(f"{fw.label} 발견 (매치 {fw.match_count}회)", fw.strength, "required"))

        # v0.2 연결: extract_array_candidates → find_big_array
        try:
            from bigarray_v0_2 import find_big_array
            from extract_arrays_v0_2 import extract_array_candidates

            candidates = extract_array_candidates(html or "")
            if not candidates:
                # 마커는 있는데 추출 가능한 배열 후보가 없음
                evidence.append(
                    Evidence("프레임워크 마커 있으나 추출 배열 후보 없음 — 데이터가 다른 위치/방식", MEDIUM, "bonus")
                )
                return Judgment(
                    value="HYDRATION_NO_ARRAY (마커 있으나 배열 추출 실패)",
                    confidence=compute_confidence(True, evidence),
                    evidence=evidence,
                )

            result = find_big_array(candidates)
            if result["winner"] is None:
                # 후보는 있으나 강등 (점수 낮음 또는 의미 키 없음)
                evidence.append(
                    Evidence(
                        f"배열 후보 {len(candidates)}개 모두 강등 ({result['below_threshold']}) — "
                        f"콘텐츠성 키 없는 시스템 데이터로 추정",
                        MEDIUM,
                        "bonus",
                    )
                )
                return Judgment(
                    value=f"HYDRATION_NO_DATA ({result['below_threshold']})",
                    confidence=compute_confidence(True, evidence),
                    evidence=evidence,
                )

            # winner 발견 — 단, '데이터다움'을 한 번 더 검사한다.
            winner_idx = next(i for i, t in enumerate(result["ranked"]) if t[0] == result["winner"])
            _, score, ev_dict, length = result["ranked"][winner_idx]
            # 샘플 키 추출 (winner 배열의 첫 dict 항목)
            winner_arr = candidates[result["winner"]]
            sample_keys = []
            for item in winner_arr:
                if isinstance(item, dict):
                    sample_keys = list(item.keys())[:10]
                    break

            # --- CSR 감지 (실사이트 검증으로 발견된 빈틈, 명세 §3.4 CSR / §8 DoD) ---
            # winner가 임계값을 넘겨도, '데이터'가 아니라 '메타데이터'일 수 있다.
            # foodpanda 사례: winner가 길이1 JSON-LD 메타(@context/@type/publisher).
            # 우리는 JS를 실행 못 하므로 "확실히 CSR"이라 단정하지 않고 "의심"으로 본다.
            from bigarray_v0_2 import VALUABLE_KEYS

            winner_keys_lower = {k.lower() for k in sample_keys}
            # JSON-LD 스키마 키(@context/@type 등)는 강한 메타데이터 신호.
            # url/name/publisher/image 같은 Schema.org 메타 필드는 일반 데이터에서도
            # 가치 키지만, @context/@type과 함께 나오면 페이지/사이트 설명일 가능성이 커서
            # CSR 판정용 가치 집계에서는 제외한다. 단, price/rating/sku 같은 실제 데이터 키는 유지.
            has_schema_at_keys = any(k.startswith("@") for k in sample_keys)
            JSONLD_META_KEYS = {"publisher", "url", "name", "description", "image"}
            valuable_hits = winner_keys_lower & VALUABLE_KEYS
            if has_schema_at_keys:
                valuable_hits = valuable_hits - JSONLD_META_KEYS
            # 가치 키가 '충분히' 많은가 (하나만으론 부족 — url 하나로 데이터 단정 방지)
            enough_valuable = len(valuable_hits) >= 2

            looks_like_metadata = has_schema_at_keys and not enough_valuable
            too_short_and_thin = length < 3 and not enough_valuable

            if looks_like_metadata or too_short_and_thin:
                # 데이터답지 않음 → CSR 의심. 첫 HTML엔 쓸 데이터 없음 → 2단계 필요.
                reason = (
                    "winner가 메타데이터성(JSON-LD 스키마 키, 가치 키 없음)"
                    if looks_like_metadata
                    else f"winner가 너무 짧고(길이 {length}) 가치 키 빈약"
                )
                evidence.append(
                    Evidence(
                        f"쓸 만한 데이터 배열 없음 — {reason}. winner='{result['winner']}' 샘플 키: {sample_keys}",
                        MEDIUM,
                        "bonus",
                    )
                )
                evidence.append(
                    Evidence("첫 HTML에 데이터 배열 없음 → JS 렌더링(Playwright 2단계) 필요 가능성", MEDIUM, "bonus")
                )
                # CSR_SUSPECTED는 고신뢰로 단정하지 않음 (명세 §5)
                return Judgment(
                    value="CSR_SUSPECTED (2단계 Playwright 필요)",
                    confidence=0.5,
                    evidence=evidence,
                )

            # 진짜 데이터 배열 — SSR_HYDRATED. FULL/PARTIAL 세분화 (§3.4/§3.6).
            evidence.append(
                Evidence(
                    f"데이터 배열 winner='{result['winner']}' "
                    f"(점수 {score:.2f}, 길이 {length}, 샘플 키: {sample_keys})",
                    STRONG,
                    "bonus",
                )
            )
            if len(result["ranked"]) > 1:
                evidence.append(
                    Evidence(f"기타 배열 후보 {len(result['ranked']) - 1}개 (점수 내림차순)", WEAK, "bonus")
                )

            # totalCount·hasMore 등으로 '전부냐 일부냐' 판정
            from extract_arrays_v0_2 import detect_completeness_signals

            comp = detect_completeness_signals(html, length)
            if comp["verdict"] == "partial":
                evidence.append(
                    Evidence(f"일부만 받음 — {comp['reason']}. 전체 수집엔 페이지네이션 추적 필요", STRONG, "bonus")
                )
                value = "SSR_PARTIAL (페이지네이션 추적 필요)"
            elif comp["verdict"] == "full":
                evidence.append(Evidence(f"전체로 보임 — {comp['reason']}", MEDIUM, "bonus"))
                value = "SSR_FULL (1회 수집으로 충분 추정)"
            else:
                # 신호 없음 — 단정 안 함 (명세 §5)
                evidence.append(Evidence(f"완전성 신호 없음 — {comp['reason']}", WEAK, "bonus"))
                value = "SSR_HYDRATED (FULL/PARTIAL 미확정 — 보조신호 없음)"

            return Judgment(
                value=value,
                confidence=compute_confidence(True, evidence),
                evidence=evidence,
            )
        except ImportError:
            # v0.2 모듈 없으면 기존 hydration_candidate로 폴백
            return Judgment(
                value="hydration_candidate (v0.2 모듈 미로드)",
                confidence=compute_confidence(True, evidence),
                evidence=evidence,
            )

    # 마커 없음 — 그래도 HTML 구조에 데이터 배열이 있을 수 있다 (quotes/books 같은 옛날식 SSR).
    # 추출을 density/size 게이트 *밖에서* 먼저 시도한다 (게이트 안에 두면 div 데이터를
    # 못 세는 작은 페이지가 추출도 못 하고 빠져나가는 빈틈이 있었음).
    try:
        from bigarray_v0_2 import find_big_array
        from extract_arrays_v0_2 import detect_completeness_signals, extract_array_candidates

        candidates = extract_array_candidates(html or "")
        if candidates:
            result = find_big_array(candidates)
            if result["winner"] and result["winner_score"] >= 0.30:
                w_idx = next(i for i, t in enumerate(result["ranked"]) if t[0] == result["winner"])
                _, score, _, length = result["ranked"][w_idx]
                winner_arr = candidates[result["winner"]]
                sample_keys = []
                for item in winner_arr:
                    if isinstance(item, dict):
                        sample_keys = list(item.keys())[:10]
                        break
                evidence.append(
                    Evidence(
                        f"데이터 배열 winner='{result['winner']}' "
                        f"(점수 {score:.2f}, 길이 {length}, 샘플 키: {sample_keys})",
                        STRONG,
                        "required",
                    )
                )
                comp = detect_completeness_signals(html or "", length)
                if comp["verdict"] == "partial":
                    evidence.append(Evidence(f"일부만 받음 — {comp['reason']}", STRONG, "bonus"))
                    value = "SSR_PARTIAL (페이지네이션 추적 필요)"
                elif comp["verdict"] == "full":
                    evidence.append(Evidence(f"전체로 보임 — {comp['reason']}", MEDIUM, "bonus"))
                    value = "SSR_FULL (1회 수집으로 충분 추정)"
                else:
                    value = "SSR_STATIC (HTML 구조 데이터, 페이지네이션 확인 권장)"
                return Judgment(value=value, confidence=compute_confidence(True, evidence), evidence=evidence)
    except ImportError:
        pass

    # 추출된 데이터 배열 없음 — STATIC_HTML 또는 CSR
    if _looks_like_js_shell(content_profile, body_size):
        evidence.append(
            Evidence(
                f"보이는 콘텐츠 적음 ({content_profile.visible_text_chars}자, "
                f"의미 노드 {text_body_density}개) + 스크립트 비중 높음 "
                f"({content_profile.script_count}개/{content_profile.script_chars}자) — CSR 의심",
                MEDIUM,
                "required",
            )
        )
        return Judgment(
            value=RenderMode.CSR.value,
            confidence=compute_confidence(True, evidence),
            evidence=evidence,
        )

    # density(콘텐츠 요소 수)와 보이는 텍스트 중 하나라도 충분하면 정적 HTML로 판정.
    if (
        content_profile.semantic_nodes >= 5
        or content_profile.div_span_nodes >= 6
        or content_profile.visible_text_chars >= 500
        or (body_size > 5000 and content_profile.visible_text_chars >= 300)
    ):
        evidence.append(
            Evidence(
                f"본문 콘텐츠 요소 {text_body_density}개"
                f"(semantic {content_profile.semantic_nodes}, div/span {content_profile.div_span_nodes})"
                f"·보이는 텍스트 {content_profile.visible_text_chars}자"
                f"·크기 {body_size}바이트 (구조화 배열은 미발견)",
                STRONG if text_body_density >= 5 else MEDIUM,
                "required",
            )
        )
        return Judgment(
            value=RenderMode.STATIC_HTML.value,
            confidence=compute_confidence(True, evidence),
            evidence=evidence,
        )

    if body_size < 2000 and text_body_density < 3 and content_profile.visible_text_chars < 200:
        evidence.append(
            Evidence(
                f"본문 매우 작음 ({body_size}바이트, 콘텐츠 요소 {text_body_density}개, "
                f"보이는 텍스트 {content_profile.visible_text_chars}자) — CSR 의심",
                MEDIUM,
                "required",
            )
        )
        return Judgment(
            value=RenderMode.CSR.value,
            confidence=compute_confidence(True, evidence),
            evidence=evidence,
        )

    return Judgment(value=RenderMode.UNKNOWN.value, confidence=0.0, evidence=evidence)
