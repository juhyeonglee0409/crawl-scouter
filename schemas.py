"""Shared schema objects for the crawl scout diagnostic."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

from api_body_summary import redact_url_secrets

VERSION = "0.10.1"
DEFAULT_UA = f"CharlesSmith/{VERSION}"
TIMEOUT = 15.0
RETRIES = 2
BACKOFF_SECONDS = (2, 5)
DEFAULT_DELAY = 2.0
PLAYWRIGHT_TIMEOUT_MS = 15_000
PLAYWRIGHT_SETTLE_MS = 2_000

STRONG = 0.4
MEDIUM = 0.2
WEAK = 0.1


class RenderMode(str, Enum):
    SSR_FULL = "ssr_full"
    SSR_PARTIAL = "ssr_partial"
    CSR = "csr"
    STATIC_HTML = "static_html"
    VERIFICATION_GATE = "verification_gate"
    UNKNOWN = "unknown"


class DataLocation(str, Enum):
    HTML_TABLE = "html_table"
    SCRIPT_JSON = "script_json"
    NEXT_FLIGHT = "next_flight"
    NEXT_DATA = "next_data"
    NUXT = "nuxt"
    SVELTEKIT = "sveltekit"
    JSON_LD = "json_ld"
    API_CANDIDATE = "api_candidate"
    GRAPHQL_CANDIDATE = "graphql_candidate"
    UNKNOWN = "unknown"


class CollectionMethod(str, Enum):
    REQUESTS = "requests"
    API_DIRECT = "api_direct"
    JS_RENDER = "js_render"
    SITEMAP_FIRST = "sitemap_first"
    MANUAL_REVIEW = "manual_review"


class GateStatus(str, Enum):
    NONE = "none"
    PASSED = "passed"
    RESTRICTED = "restricted"
    NOT_ATTEMPTED = "not_attempted"
    PHASE2_ERROR = "phase2_error"


class BestPath(str, Enum):
    API_DIRECT = "api_direct"
    REQUESTS = "requests"
    RSC_PAYLOAD = "rsc_payload"
    SITEMAP_FIRST = "sitemap_first"
    PLAYWRIGHT = "playwright"
    MANUAL_REVIEW = "manual_review"


@dataclass
class LLMConfig:
    enabled: bool = False
    model: str = "claude-sonnet-4-20250514"
    api_key: Optional[str] = None
    max_retries: int = 2
    timeout_seconds: float = 30.0
    batch_mode: bool = True


@dataclass
class LLMDataType:
    data_type_name: str
    item_count: str
    key_fields: str
    summary: str


@dataclass
class LLMStrategy:
    briefing: str
    confidence_note: str


@dataclass
class LLMGateInterpretation:
    interpretation: str
    practical_impact: str
    fallback: str
    added_difficulty: str
    added_time: str


@dataclass
class LLMTermsInterpretation:
    interpretation: str
    nuance: str
    recommendation: str
    is_legal_judgment: bool = False


@dataclass
class LLMInterpretation:
    data_type: Optional[LLMDataType] = None
    strategy: Optional[LLMStrategy] = None
    gate: Optional[LLMGateInterpretation] = None
    terms: Optional[LLMTermsInterpretation] = None
    brief: Optional[str] = None
    model_used: Optional[str] = None
    total_input_tokens: Optional[int] = None
    total_output_tokens: Optional[int] = None
    cost_estimate_usd: Optional[float] = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "data_type": (self.data_type.__dict__.copy() if self.data_type is not None else None),
            "strategy": (self.strategy.__dict__.copy() if self.strategy is not None else None),
            "gate": (self.gate.__dict__.copy() if self.gate is not None else None),
            "terms": (self.terms.__dict__.copy() if self.terms is not None else None),
            "brief": self.brief,
            "model_used": self.model_used,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "cost_estimate_usd": self.cost_estimate_usd,
            "error": self.error,
        }


@dataclass
class ProtocolConfig:
    enabled: bool = True
    agent_prompt_enabled: bool = False


@dataclass
class ProtocolPreCheck:
    robots_status: str
    robots_detail: str
    gate_status: str
    gate_detail: str
    login_required: bool
    terms_flag: bool
    terms_detail: str
    risk_level: str


@dataclass
class ProtocolConnectionTest:
    method: str
    url: str
    headers: dict[str, str]
    expected_status: int
    expected_content_type: str
    sample_response_hint: str


@dataclass
class ProtocolRetry:
    max_retries: int
    backoff_seconds: list[int]
    stop_on: list[str]


@dataclass
class ProtocolPagination:
    type: str
    pattern: Optional[str]
    total_items: Optional[int]
    items_per_page: Optional[int]
    total_pages: Optional[int]


@dataclass
class ProtocolCollectionPlan:
    source: str
    fields: list[str]
    pagination: ProtocolPagination
    delay_seconds: float
    retry: ProtocolRetry
    estimated_items: Optional[int]
    estimated_time: str
    sample_record_hint: dict[str, object] = field(default_factory=dict)
    json_path_hints: list[str] = field(default_factory=list)
    selector_hints: list[str] = field(default_factory=list)
    wait_condition: Optional[str] = None


@dataclass
class ProtocolStorage:
    format: str
    columns: list[str]
    filename_pattern: str
    encoding: str


@dataclass
class ProtocolVerification:
    expected_row_count: Optional[int]
    null_ratio_threshold: float
    dedup_key: Optional[str]
    sample_check_count: int


@dataclass
class ExecutionProtocol:
    version: str
    generated_at: str
    target_url: str
    best_path: str
    best_path_trace: list[str]
    pre_check: ProtocolPreCheck
    connection_test: Optional[ProtocolConnectionTest]
    collection_plan: Optional[ProtocolCollectionPlan]
    storage: Optional[ProtocolStorage]
    verification: Optional[ProtocolVerification]
    agent_prompt: Optional[str]
    notes: list[str]
    transport: str = "httpx"
    profile_required: bool = False
    profile_summary: Optional["ProfileSummary"] = None
    rsc_payload_candidates: list["RscPayloadCandidate"] = field(default_factory=list)
    diagnostic_findings: dict[str, Any] = field(default_factory=dict)
    recovery_plan: list[dict[str, Any]] = field(default_factory=list)
    url_resolution_needed: bool = False
    profile_or_session_likely_needed: bool = False
    arthur_inspect_recommended: bool = True
    browser_probe: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class BoundarySignal:
    source: str
    signal: str
    severity: str
    action: str
    detail: str = ""
    target: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ProfileSummary:
    provided: bool = False
    type: str = "none"
    status: str = "not_provided"
    transport: Optional[str] = None
    header_names: list[str] = field(default_factory=list)
    cookie_names: list[str] = field(default_factory=list)
    user_agent_provided: bool = False
    secret_values_logged: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TransportTrace:
    phase: str
    transport: str
    status_code: Optional[int] = None
    title: Optional[str] = None
    content_type: Optional[str] = None
    bytes: Optional[int] = None
    checkpoint_detected: Optional[bool] = None
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RscPayloadCandidate:
    index: int
    rows: int
    keys: list[str]
    types: list[str]
    classification: str
    source: str = "next_rsc"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Evidence:
    text: str
    strength: float  # 0.4 / 0.2 / 0.1
    kind: str = "neutral"  # "required" | "bonus" | "neutral"


@dataclass
class Judgment:
    """v4 §10 — confidence 산출 규칙 적용된 판정 결과."""

    value: str
    confidence: float
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "confidence": round(self.confidence, 3),
            "evidence": [{"text": e.text, "strength": e.strength, "kind": e.kind} for e in self.evidence],
        }


def compute_confidence(required_met: bool, all_evidence: list[Evidence]) -> float:
    """v4 §10.3 — base(0.6) + sum(bonus strength), cap at 1.0.

    필수 미충족이면 UNKNOWN 강등용 0.0 반환.
    """
    if not required_met:
        return 0.0
    base = 0.6
    bonus = sum(e.strength for e in all_evidence if e.kind == "bonus")
    return min(1.0, base + bonus)


def confidence_label(c: float) -> str:
    """v4 §10.5 — 사람이 읽는 형태."""
    if c >= 0.75:
        return "고신뢰"
    if c >= 0.5:
        return "중신뢰"
    return "저신뢰"


@dataclass
class RobotsResult:
    fetched: bool
    status_code: Optional[int]
    encoding_used: Optional[str]
    parse_success: bool
    allowed_for_ua: Optional[bool]
    crawl_delay: Optional[float]
    sitemaps: list[str]
    fallback_used: bool
    raw_size: int
    final_url: Optional[str] = None  # redirect 따라간 후 최종 URL
    redirect_chain: list[str] = field(default_factory=list)  # 따라간 URL들
    error: Optional[str] = None


@dataclass
class HttpProbe:
    final_url: str
    status_code: int
    redirect_chain: list[str]
    content_type: Optional[str]
    encoding: Optional[str]
    content_length: int
    response_headers: dict
    title: Optional[str]
    meta_description: Optional[str]
    elapsed_ms: int


@dataclass
class FrameworkDetection:
    location: DataLocation
    label: str
    strength: float
    match_count: int  # 같은 마커가 여러 번 나오는 경우 (예: __next_f chunk들)


@dataclass(init=False)
class GateSignal:
    access_restricted: bool
    reason: str
    evidence: list[Evidence]
    provider: Optional[str] = None
    is_unknown_mitigation: bool = False
    provider_signals: list[str] = field(default_factory=list)

    def __init__(
        self,
        access_restricted: Optional[bool] = None,
        reason: str = "",
        evidence: Optional[list[Evidence]] = None,
        provider: Optional[str] = None,
        is_unknown_mitigation: bool = False,
        provider_signals: Optional[list[str]] = None,
    ):
        if access_restricted is None:
            access_restricted = False
        self.access_restricted = bool(access_restricted)
        self.reason = reason
        self.evidence = evidence or []
        self.provider = provider
        self.is_unknown_mitigation = is_unknown_mitigation
        self.provider_signals = provider_signals or []


@dataclass
class HtmlContentProfile:
    visible_text_chars: int
    meaningful_nodes: int
    semantic_nodes: int
    div_span_nodes: int
    script_chars: int
    script_count: int
    has_app_root: bool


@dataclass
class SitemapCandidate:
    url: str
    discovered_from: str  # "robots" | "common_path"
    head_status: Optional[int]
    head_content_type: Optional[str]
    likely_valid: bool
    validation_reason: str = ""


@dataclass
class ApiHeadResult:
    """§3.5 HEAD 검증 결과."""

    url: str
    original_grade: str
    verified_grade: str  # "A" | "B" | "rejected"
    head_status: Optional[int]
    content_type: Optional[str]
    verification: str  # "confirmed" | "pending" | "rejected" | "error"
    reason: str


@dataclass
class BrowserApiObservation:
    """브라우저가 실제로 호출한 XHR/fetch 응답."""

    url: str
    method: str
    resource_type: str
    status: Optional[int]
    content_type: Optional[str]
    grade: str = "A"
    reason: str = "브라우저 XHR/fetch 실제 호출"
    error: Optional[str] = None

    body_summary: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict:
        out = {
            "url": redact_url_secrets(self.url),
            "method": self.method,
            "resource_type": self.resource_type,
            "status": self.status,
            "content_type": self.content_type,
            "grade": self.grade,
            "reason": self.reason,
            "error": self.error,
        }
        if self.body_summary is not None:
            out["body_summary"] = self.body_summary
        return out


@dataclass
class BrowserCookieObservation:
    """설정된 쿠키 메타데이터. 값은 저장하지 않는다."""

    name: str
    domain: str
    path: str
    secure: bool
    http_only: bool
    same_site: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "domain": self.domain,
            "path": self.path,
            "secure": self.secure,
            "http_only": self.http_only,
            "same_site": self.same_site,
        }


@dataclass
class PlaywrightPhase2Result:
    """v0.4 2단계 결과. 실패도 리포트 가능한 정상 상태로 둔다."""

    attempted: bool
    trigger: str
    ok: bool
    error: Optional[str] = None
    elapsed_ms: Optional[int] = None
    status_code: Optional[int] = None
    rendered_url: Optional[str] = None
    rendered_html_length: Optional[int] = None
    rendered_title: Optional[str] = None
    rendered_frameworks: list[FrameworkDetection] = field(default_factory=list)
    rendered_judgment: Optional[Judgment] = None
    observed_apis: list[BrowserApiObservation] = field(default_factory=list)
    cookies: list[BrowserCookieObservation] = field(default_factory=list)
    challenge_passed: Optional[bool] = None
    challenge_reason: Optional[str] = None
    gate_status: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "attempted": self.attempted,
            "trigger": self.trigger,
            "ok": self.ok,
            "error": self.error,
            "elapsed_ms": self.elapsed_ms,
            "status_code": self.status_code,
            "rendered_url": self.rendered_url,
            "rendered_html_length": self.rendered_html_length,
            "rendered_title": self.rendered_title,
            "rendered_frameworks": [
                {
                    "location": fw.location.value,
                    "label": fw.label,
                    "strength": fw.strength,
                    "match_count": fw.match_count,
                }
                for fw in self.rendered_frameworks
            ],
            "rendered_judgment": (self.rendered_judgment.to_dict() if self.rendered_judgment is not None else None),
            "observed_apis": [api.to_dict() for api in self.observed_apis],
            "cookies": [cookie.to_dict() for cookie in self.cookies],
            "challenge_passed": self.challenge_passed,
            "challenge_reason": self.challenge_reason,
            "gate_status": self.gate_status,
        }


@dataclass
class ProfilePhase2Result:
    attempted: bool
    trigger: str
    transport: str
    profile_used: bool
    ok: bool
    checkpoint_cleared: bool = False
    error: Optional[str] = None
    elapsed_ms: Optional[int] = None
    status_code: Optional[int] = None
    rendered_url: Optional[str] = None
    rendered_html_length: Optional[int] = None
    rendered_title: Optional[str] = None
    rendered_content_type: Optional[str] = None
    gate_status: Optional[str] = None
    rendered_frameworks: list[FrameworkDetection] = field(default_factory=list)
    rendered_judgment: Optional[Judgment] = None
    rsc_push_count: int = 0
    rsc_payload_candidates: list[RscPayloadCandidate] = field(default_factory=list)
    raw_artifact: Optional[str] = None
    raw_artifact_saved: bool = False
    raw_artifact_save_reason: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "attempted": self.attempted,
            "trigger": self.trigger,
            "transport": self.transport,
            "profile_used": self.profile_used,
            "ok": self.ok,
            "checkpoint_cleared": self.checkpoint_cleared,
            "error": self.error,
            "elapsed_ms": self.elapsed_ms,
            "status_code": self.status_code,
            "rendered_url": self.rendered_url,
            "rendered_html_length": self.rendered_html_length,
            "rendered_title": self.rendered_title,
            "rendered_content_type": self.rendered_content_type,
            "gate_status": self.gate_status,
            "rendered_frameworks": [
                {
                    "location": fw.location.value,
                    "label": fw.label,
                    "strength": fw.strength,
                    "match_count": fw.match_count,
                }
                for fw in self.rendered_frameworks
            ],
            "rendered_judgment": (self.rendered_judgment.to_dict() if self.rendered_judgment is not None else None),
            "rsc_push_count": self.rsc_push_count,
            "rsc_payload_candidates": [item.to_dict() for item in self.rsc_payload_candidates],
            "raw_artifact": self.raw_artifact,
            "raw_artifact_saved": self.raw_artifact_saved,
            "raw_artifact_save_reason": self.raw_artifact_save_reason,
        }


@dataclass
class ScoutReport:
    url: str
    timestamp: str
    diagnostic_version: str
    diagnostic_ua: str
    delay_used: float
    robots: RobotsResult
    http: HttpProbe
    frameworks: list[FrameworkDetection]
    rendering_judgment: Judgment
    sitemap_candidates: list[SitemapCandidate]
    extra_signals: dict[str, Any] = field(
        default_factory=dict
    )  # [머지] pro signals: api_grades/graphql/pagination/time
    llm_interpretation: Optional[LLMInterpretation] = None
    protocol: Optional[ExecutionProtocol] = None


def robots_status_label(robots: RobotsResult) -> str:
    """리포트용 robots 상태. 불명일 때는 이유를 함께 표시한다."""
    if robots.allowed_for_ua is True:
        if robots.status_code and 400 <= robots.status_code < 500 and robots.status_code != 429:
            return f"허용 (robots HTTP {robots.status_code}, RFC 9309: robots 없음)"
        return "허용"
    if robots.allowed_for_ua is False:
        if robots.status_code and 500 <= robots.status_code < 600:
            return f"차단 (robots HTTP {robots.status_code}, 서버 오류 보수적 처리)"
        return "차단"

    if not robots.fetched:
        return "불명 (robots.txt 요청 실패)"
    if robots.status_code == 429:
        return "불명 (robots.txt 429 rate limit/challenge)"
    if robots.status_code and 500 <= robots.status_code < 600:
        return f"불명 (robots.txt HTTP {robots.status_code} 서버 오류)"
    if robots.status_code and 300 <= robots.status_code < 400:
        return f"불명 (robots.txt redirect 확인 필요: HTTP {robots.status_code})"
    if robots.status_code == 200 and not robots.parse_success:
        return "불명 (robots.txt 파싱 실패)"
    if not robots.parse_success:
        return "불명 (robots 정책 해석 실패)"
    return "불명 (robots 규칙 판단 불가)"
