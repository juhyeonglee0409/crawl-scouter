"""정적 HTML/JS에서 뽑는 보조 신호 (scouter-pro).

설계 문서 §3.5/§3.6이 상세히 약속했으나 동기 v0.2 코드에는 *없던* 부분:
  · 숨은 JSON API 후보 등급화 (A/B/C/D)
  · GraphQL 특유 신호
  · 페이지네이션 신호 + totalCount 추출
  · SSR_FULL vs SSR_PARTIAL 가르는 보조 신호 (hasMore/nextCursor/무한스크롤)

이 모듈은 '신고만' 한다 — 자동 호출/우회는 안 함(설계 레드라인).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ============================================================
# 숨은 JSON API 후보 등급화 (§3.5)
# ============================================================

API_URL_RE = re.compile(r'["\'`](/(?:api[-_]?docs?|api|v\d|ajax|json|graphql|_next/data)/[^"\'`\s]*)["\'`]')
# 실제 호출 정황 — fetch("/api/..") / axios.get('/v1/..')
API_CALL_RE = re.compile(r'(?:fetch|axios\.\w+|\.get|\.post)\s*\(\s*["\'`](/[^"\'`\s]+)["\'`]')


@dataclass
class ApiCandidate:
    url: str
    grade: str  # A | B | C | D
    reason: str
    api_kind: str = "data_api"
    usable_for_collection: bool = True


_API_NOISE_RULES = [
    (
        re.compile(r"(^|[/_.-])(ad|ads|adservice|advertising|banner|gfp|veta)([/_.-]|$)", re.I),
        "ad_api",
        "광고/노출 계측 API로 추정",
    ),
    (
        re.compile(r"(^|[/_.-])(log|logs|collect|analytics|beacon|pixel|telemetry|metrics|events?)([/_.-]|$)", re.I),
        "tracking_api",
        "로그/분석/추적 API로 추정",
    ),
    (
        re.compile(r"(^|[/_.-])(auth|login|logout|session|oauth|token|csrf)([/_.-]|$)", re.I),
        "auth_api",
        "인증/세션 API로 추정",
    ),
]


def classify_api_candidate(url: str) -> tuple[str, bool, str]:
    """수집용 데이터 API와 광고/로그/인증 API를 분리한다."""
    text = (url or "").lower()
    for pattern, api_kind, reason in _API_NOISE_RULES:
        if pattern.search(text):
            return api_kind, False, reason
    return "data_api", True, "데이터 API 후보"


def grade_api_candidates(html: str) -> list[ApiCandidate]:
    """API 후보를 등급화. 단순 문자열 매칭(D)부터 호출 정황 확인(A)까지.

    설계 §3.5: "JS 번들엔 /api/ 가 수없이 나온다. 단순 매칭은 노이즈."
    HEAD 검증은 네트워크가 필요하므로 verify 모듈에서 별도 수행(A/B 후보만).
    """
    called = set(API_CALL_RE.findall(html))
    url_hits = set(API_URL_RE.findall(html))

    out: dict[str, ApiCandidate] = {}
    for u in called:
        api_kind, usable, class_reason = classify_api_candidate(u)
        grade = "A" if usable else "D"
        # 호출 정황과 함께 발견 → A급
        out[u] = ApiCandidate(u, grade, f"fetch/axios 호출과 함께 발견; {class_reason}", api_kind, usable)
    for u in url_hits:
        if u in out:
            continue
        api_kind, usable, class_reason = classify_api_candidate(u)
        # API스러운 경로지만 호출 정황은 미확인 → B급
        # 단 /api-docs/ 류 문서 경로는 D급으로 강등
        if re.search(r"/api[-_]?docs?/", u):
            out[u] = ApiCandidate(u, "D", "문서 경로 추정(/api-docs)", "docs_api", False)
        elif not usable:
            out[u] = ApiCandidate(u, "D", f"수집용 API에서 제외; {class_reason}", api_kind, False)
        else:
            out[u] = ApiCandidate(u, "B", f"JS 번들 내 URL 후보; {class_reason}", api_kind, usable)
    return sorted(out.values(), key=lambda c: c.grade)


# ============================================================
# GraphQL 신호 (§3.5)
# ============================================================


@dataclass
class GraphQLSignal:
    is_candidate: bool
    grade: str  # A (신호 2+) | C (URL만) | none
    signals: list[str] = field(default_factory=list)


_GQL_PATTERNS = [
    (re.compile(r"\b(query|mutation)\s*[\w$]*\s*[({]"), "query/mutation 문법"),
    (re.compile(r"\bfragment\s+\w+\s+on\b"), "fragment 정의"),
    (re.compile(r"gql`"), "gql`` 태그드 템플릿"),
    (re.compile(r"\b(Apollo|Relay|urql)\b"), "GraphQL 클라이언트 import"),
    (re.compile(r'"__typename"'), "__typename 필드"),
    (re.compile(r'"id"\s*:\s*"[0-9a-f]{40,64}"\s*,\s*"variables"'), "persisted query 해시"),
]


def detect_graphql(html: str) -> GraphQLSignal:
    hits = [label for rx, label in _GQL_PATTERNS if rx.search(html)]
    has_url = bool(re.search(r"/graphql\b", html))
    if len(hits) >= 2:
        return GraphQLSignal(True, "A", hits)
    if has_url:
        return GraphQLSignal(True, "C", (hits + ["/graphql URL"]) if hits else ["/graphql URL"])
    if hits:
        return GraphQLSignal(True, "C", hits)
    return GraphQLSignal(False, "none", [])


# ============================================================
# 페이지네이션 + totalCount 추출 (§3.6)
# ============================================================

_TOTAL_KEYS = [
    "totalcount",
    "total_count",
    "total",
    "totalresults",
    "totalitems",
    "count",
    "totalpages",
    "전체",
    "총건수",
]
_TOTAL_RE = re.compile(
    r'["\'](?:' + "|".join(_TOTAL_KEYS) + r')["\']\s*:\s*(\d{2,})',
    re.IGNORECASE,
)
_PER_PAGE_RE = re.compile(
    r'["\'](?:pagesize|per_page|perpage|limit|size|pagecount)["\']\s*:\s*(\d{1,4})',
    re.IGNORECASE,
)


@dataclass
class PaginationSignal:
    kinds: list[str]  # query_param | cursor | infinite_scroll
    total_count: int | None
    per_page: int | None
    has_more: bool
    next_cursor: bool


def detect_pagination(html: str) -> PaginationSignal:
    kinds = []
    if re.search(r"[?&](page|offset)=", html):
        kinds.append("query_param")
    has_more = bool(re.search(r'"hasmore"\s*:\s*true', html, re.I))
    next_cursor = bool(re.search(r'"(nextcursor|endcursor|next_cursor)"\s*:', html, re.I))
    if next_cursor or re.search(r'"cursor"\s*:', html, re.I):
        kinds.append("cursor")
    if re.search(r"IntersectionObserver|infinite[-_]?scroll|loadMore|fetchMore", html, re.I):
        kinds.append("infinite_scroll")

    totals = [int(x) for x in _TOTAL_RE.findall(html)]
    total_count = max(totals) if totals else None
    pers = [int(x) for x in _PER_PAGE_RE.findall(html)]
    # 페이지당 항목수로 그럴듯한 범위(5~500)만 채택
    pers = [p for p in pers if 5 <= p <= 500]
    per_page = min(pers) if pers else None

    return PaginationSignal(kinds, total_count, per_page, has_more, next_cursor)


# ============================================================
# SSR_FULL vs SSR_PARTIAL (§3.4 — 부분 렌더링 함정)
# ============================================================


@dataclass
class FullnessVerdict:
    verdict: str  # SSR_FULL | SSR_PARTIAL | UNKNOWN
    confidence_hint: str  # strong | medium | weak
    reasons: list[str]


def judge_fullness(winner_len: int, pg: PaginationSignal) -> FullnessVerdict:
    """배열을 찾았을 때 "이게 전부인가"를 교차 확인.

    설계 §3.4 교차검증 우선순위:
      size_match(STRONG) > hasMore/nextCursor(STRONG) > 무한스크롤(MEDIUM)
    """
    reasons = []
    # 1. totalCount와 길이 일치 → FULL (강신호)
    if pg.total_count is not None:
        if winner_len == pg.total_count:
            return FullnessVerdict("SSR_FULL", "strong", [f"배열 길이 {winner_len} == totalCount {pg.total_count}"])
        if winner_len < pg.total_count:
            return FullnessVerdict(
                "SSR_PARTIAL", "strong", [f"배열 길이 {winner_len} < totalCount {pg.total_count} (일부만)"]
            )
    # 2. hasMore/nextCursor → PARTIAL (강신호)
    if pg.has_more:
        reasons.append('"hasMore": true')
        return FullnessVerdict("SSR_PARTIAL", "strong", reasons)
    if pg.next_cursor:
        reasons.append("nextCursor 존재")
        return FullnessVerdict("SSR_PARTIAL", "strong", reasons)
    # 3. 무한스크롤 마커 → PARTIAL 의심 (중간 신호)
    if "infinite_scroll" in pg.kinds:
        return FullnessVerdict("SSR_PARTIAL", "medium", ["무한스크롤 마커(IntersectionObserver/loadMore)"])
    # 4. 신호 없음 + totalCount 없음 → 조심스럽게 FULL (가점 없이)
    return FullnessVerdict("SSR_FULL", "weak", ["페이지네이션/더보기 신호 없음 — 조심스럽게 FULL(미확정)"])


# ============================================================
# 수집 규모 → 시간 환산 (§3.6)
# ============================================================


def estimate_collection_time(total_count: int | None, per_page: int | None, delay_sec: float) -> str:
    """전수 수집 소요시간 추산. 설계 §3.6: totalCount × delay ÷ 페이지당."""
    if total_count is None:
        return "규모 미상 — totalCount 부재(cursor 기반일 수 있음). 전수 시간 추정 불가."
    pp = per_page or 100
    requests = max(1, -(-total_count // pp))  # ceil
    seconds = requests * delay_sec
    if seconds < 60:
        human = f"약 {seconds:.0f}초"
    elif seconds < 3600:
        human = f"약 {seconds / 60:.0f}분"
    else:
        human = f"약 {seconds / 3600:.1f}시간"
    return (
        f"~{total_count:,}개 (근거: totalCount), 페이지당 {pp}개, delay {delay_sec:g}초 → 요청 {requests:,}회, {human}"
    )


# ============================================================
# §3.8 — selector 안정성
# ============================================================

# 난수성 클래스 패턴: css-modules, styled-components, emotion, turbopack 등
_RANDOM_CLASS_RE = re.compile(
    r"\b(?:"
    r"css-[a-z0-9]{4,}"  # emotion: css-1a2b3c
    r"|sc-[a-zA-Z0-9]{5,}"  # styled-components: sc-AbCdEf
    r"|_[a-zA-Z0-9]{5,}"  # generic hash: _1f2g3h
    r"|[a-zA-Z]{1,3}[_-][a-zA-Z0-9]{5,}__[a-zA-Z0-9]{4,}"  # CSS modules: styles_container__abc12
    r"|[a-z]{1,4}[A-Z][a-zA-Z0-9]{8,}"  # camelCase hashes
    r")\b"
)


@dataclass
class SelectorStability:
    stability: str  # "stable" | "mixed" | "unstable"
    random_class_ratio: float
    random_class_count: int
    total_class_count: int
    has_json_ld: bool
    has_data_attrs: bool
    reasons: list[str]


def assess_selector_stability(html: str) -> SelectorStability:
    """§3.8 — 클래스명 난수 비율 + 안정적 대안 존재 여부."""
    if not html:
        return SelectorStability("unknown", 0.0, 0, 0, False, False, ["HTML 없음"])

    # 클래스 속성 추출
    class_attrs = re.findall(r'class=["\']([^"\']+)["\']', html)
    all_tokens = []
    for attr in class_attrs:
        all_tokens.extend(attr.split())

    total = len(all_tokens)
    random_count = sum(1 for t in all_tokens if _RANDOM_CLASS_RE.search(t))
    ratio = random_count / total if total > 0 else 0.0

    # 안정적 대안 확인
    has_json_ld = bool(re.search(r'type=["\']application/ld\+json["\']', html))
    has_data_attrs = bool(re.search(r"\bdata-[a-z][\w-]*=", html))

    reasons = []
    if ratio > 0.5:
        reasons.append(f"난수 클래스 비율 높음 ({random_count}/{total}, {ratio:.0%})")
        stability = "unstable"
    elif ratio > 0.2:
        reasons.append(f"난수 클래스 일부 ({random_count}/{total}, {ratio:.0%})")
        stability = "mixed"
    else:
        reasons.append(f"클래스명 안정적 ({ratio:.0%} 난수)")
        stability = "stable"

    if has_json_ld:
        reasons.append("JSON-LD 존재 → 구조화 데이터로 안정 추출 가능")
        if stability == "unstable":
            stability = "mixed"
    if has_data_attrs:
        reasons.append("data-* 속성 존재 → 안정적 selector 대안")

    return SelectorStability(stability, round(ratio, 3), random_count, total, has_json_ld, has_data_attrs, reasons)


# ============================================================
# §3.9 — 인코딩 진단
# ============================================================


@dataclass
class EncodingDiagnosis:
    declared_encoding: str | None
    has_bom: bool
    has_emoji: bool
    has_cjk: bool
    notes: list[str]


def diagnose_encoding(html: str, declared: str | None, raw_bytes: bytes | None = None) -> EncodingDiagnosis:
    """§3.9 — 인코딩 사고 위험 진단."""
    notes = []
    has_bom = False
    if raw_bytes:
        has_bom = raw_bytes[:3] == b"\xef\xbb\xbf" or raw_bytes[:2] in (b"\xff\xfe", b"\xfe\xff")
        if has_bom:
            notes.append("BOM 감지 — 파서에 따라 잔여 문자 주의")

    has_emoji = bool(re.search(r"[\U0001F300-\U0001FAD6]", html or ""))
    has_cjk = bool(re.search(r"[\u3000-\u9FFF\uAC00-\uD7AF]", html or ""))

    if has_emoji:
        notes.append("이모지 포함 — UTF-8 4바이트 처리 확인 필요")
    if has_cjk:
        notes.append("한중일 문자 포함")
    if declared and declared.lower() not in ("utf-8", "utf8"):
        notes.append(f"인코딩 {declared} — UTF-8 아님, 변환 필요할 수 있음")

    return EncodingDiagnosis(declared, has_bom, has_emoji, has_cjk, notes)


# ============================================================
# §3.7 — 합법 우선 경로 (공식 API·한국 라우팅·약관 매칭)
# ============================================================

# 공식 API / 개발자 문서 링크 탐지
_DEV_LINK_RE = re.compile(
    r'href=["\']([^"\']*(?:'
    r"/developers?|/api[-_]?docs?|/api[-_]?reference|/api[-_]?console"
    r'|/open[-_]?api|developers?\.[^"\']+|dev\.[^"\']+'
    r')[^"\']*)["\']',
    re.IGNORECASE,
)

# RSS / data portal 링크 탐지
_RSS_RE = re.compile(
    r'(?:<link[^>]+type=["\']application/(?:rss|atom)\+xml["\']'
    r'|href=["\'][^"\']*(?:/feed\.xml|/rss\.xml|/atom\.xml|/feed/?)["\'])',
    re.IGNORECASE,
)


@dataclass
class OfficialPathSignal:
    api_doc_links: list[str]
    has_rss: bool
    korean_platform: str | None  # "naver" | "kakao" | None
    korean_api_suggestion: str | None
    terms_prohibition_flag: bool
    terms_matched_context: str | None


# 한국 플랫폼 공식 API 정보
_KOREAN_PLATFORMS = {
    "naver.com": ("naver", "네이버 검색 API (https://developers.naver.com/docs/serviceapi/search/)"),
    "kakao.com": ("kakao", "카카오 검색/지도 API (https://developers.kakao.com/)"),
}

# 약관 금지 문맥 매칭 (§3.7)
_TERMS_KEYWORDS = re.compile(
    r"자동화|자동화된\s*수단|크롤링|스크래핑|프로그램을\s*이용한|봇|매크로|automated|scraping|crawling|bot",
    re.IGNORECASE,
)
_TERMS_PROHIBITION = re.compile(
    r"금지|할\s*수\s*없[다습]|하지\s*못한[다습]|동의\s*없이|사전\s*승인\s*없이|제재|이용\s*제한|prohibited|forbidden|not\s+permitted|without\s+(?:prior\s+)?consent",
    re.IGNORECASE,
)


def detect_official_paths(html: str, url: str) -> OfficialPathSignal:
    """§3.7 — 공식 API·한국 라우팅·약관 금지 문맥 탐지."""
    # 공식 API / 개발자 링크
    api_links = list(set(_DEV_LINK_RE.findall(html or "")))[:10]

    # RSS
    has_rss = bool(_RSS_RE.search(html or ""))

    # 한국 플랫폼 라우팅
    korean_platform = None
    korean_suggestion = None
    from urllib.parse import urlparse

    host = urlparse(url).netloc.lower()
    for domain, (name, suggestion) in _KOREAN_PLATFORMS.items():
        if host.endswith(domain):
            korean_platform = name
            korean_suggestion = suggestion
            break

    # 약관 금지 문맥 매칭
    terms_flag = False
    terms_context = None
    # 문장·문단 단위로 쪼개서 동시 출현 확인
    text = html or ""
    # HTML 태그 제거 (간이)
    clean = re.sub(r"<[^>]+>", " ", text)
    # 문단 단위 (빈 줄 또는 마침표)
    paragraphs = re.split(r"[.。\n]{2,}|\n", clean)
    for para in paragraphs:
        if _TERMS_KEYWORDS.search(para) and _TERMS_PROHIBITION.search(para):
            terms_flag = True
            terms_context = para.strip()[:200]
            break

    return OfficialPathSignal(api_links, has_rss, korean_platform, korean_suggestion, terms_flag, terms_context)
