"""Top-level orchestration and CLI for the crawl scout diagnostic."""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import re
import sys
import time
import traceback
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable, NoReturn, Optional, TextIO, cast
from urllib.parse import ParseResult, urlparse

from api_candidates import verify_api_candidates_head
from browser_probe import run_browser_probe
from detection import detect_gate
from fetcher import Fetcher, probe_http
from llm_layer import (
    attach_metadata,
    build_brief_payload,
    build_llm_payload,
    call_llm,
    detect_refusal,
    error_interpretation,
    merge_interpretation,
    parse_llm_response,
    rule_based_fallback,
    sanitize_for_llm,
    set_brief,
)
from playwright_phase2 import run_playwright_phase2, should_run_playwright_phase2
from profile_io import BrowserProfile, load_profile
from profile_phase2 import run_profile_phase2, should_run_profile_phase2
from protocol_builder import build_execution_protocol
from rendering import detect_frameworks, judge_rendering_v01
from report_html import format_html_report
from report_text import format_report
from robots import fetch_robots, probe_sitemap_candidates
from schemas import (
    DEFAULT_DELAY,
    DEFAULT_UA,
    VERSION,
    BoundarySignal,
    GateStatus,
    LLMConfig,
    LLMInterpretation,
    ProtocolConfig,
    RenderMode,
    ScoutReport,
    TransportTrace,
)

APP_NAME = "CrawlScouter"
APP_PERSONA = "CharlesSmith"
VALID_URL_SCHEMES = {"http", "https"}
CLI_INTRO = "🔭 Charles Smith, at your service.\n   Let me take a quiet look ahead."
CLI_INTRO_FALLBACK = "Charles Smith, at your service.\n   Let me take a quiet look ahead."
OUTPUT_DIR_ENV = "SCOUTER_OUTPUT_DIR"
PROGRESS_LABELS = {
    "robots.txt 가져오는 중...": "scouting robots.txt       -> scoped...",
    "프레임워크 마커 탐지 중...": "scouting render signals   -> profiled...",
    "차단/보안 검문 감지 중...": "scouting access gates     -> assessed...",
    "sitemap 후보 확인 중...": "scouting sitemap routes   -> mapped...",
    "리포트 생성 중...": "preparing report          -> ready...",
    "API 후보 HEAD 검증 중...": "scouting API candidates   -> checked...",
    "Playwright 2단계 브라우저 진단 중...": "scouting browser render   -> observed...",
    "Browser probe 진단 중...": "probing browser visibility -> observed...",
}


class ScouterArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        print(f"Error: {message}", file=sys.stderr)
        self.exit(2)


def _noop_progress(step: str) -> None:
    """기본 진행 콜백 — 아무것도 안 함 (조용한 모드)."""
    pass


def _cli_completion_message(args: Any, output_path: Path | str | None = None) -> Optional[str]:
    """stdout 리포트와 섞이지 않게 stderr에만 찍을 CLI 완료 메시지."""
    out_path = output_path if output_path is not None else getattr(args, "out", None)
    if args.json and not out_path:
        return None
    if args.json:
        kind = "JSON report"
    elif getattr(args, "html", False):
        kind = "HTML report"
    else:
        kind = "Scout report"
    lines = []
    if out_path:
        lines.append(f"  {kind} saved -> {out_path}")
    lines.append("  Scout complete. Returning to camp.")
    return "\n".join(lines)


def _is_network_error(exc: Exception) -> bool:
    cls = exc.__class__
    module = getattr(cls, "__module__", "")
    name = getattr(cls, "__name__", "")
    return module.startswith("httpx") and (
        "Network" in name or "Connect" in name or "Timeout" in name or "Protocol" in name
    )


def _phase2_playwright_note(report: ScoutReport) -> Optional[str]:
    phase2 = (report.extra_signals or {}).get("phase2")
    if not phase2:
        return None
    error = getattr(phase2, "error", "") or ""
    if "Playwright 사용 불가" in error or "playwright install chromium" in error:
        return "Note: Playwright 미설치. Phase 2 건너뜀. 설치: playwright install chromium"
    return None


def _print_cli_error(message: str, *, verbose: bool = False) -> None:
    if verbose:
        traceback.print_exc()
    print(message, file=sys.stderr)


def _print_cli_intro(stream: TextIO | None = None) -> None:
    target = stream or sys.stderr
    try:
        print(CLI_INTRO, file=target)
        print("", file=target, flush=True)
    except UnicodeEncodeError:
        print(CLI_INTRO_FALLBACK, file=target)
        print("", file=target, flush=True)


def _progress_label(step: str) -> str:
    if step.startswith("본문 가져오는 중"):
        return "scouting page content     -> received..."
    return PROGRESS_LABELS.get(step, step)


def _report_extension(args: Any) -> str:
    if getattr(args, "json", False):
        return ".json"
    if getattr(args, "html", False):
        return ".html"
    return ".txt"


def _domain_slug(url: str) -> str:
    host = (urlparse(url).hostname or "report").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", host).strip("_")
    return slug or "report"


def _timestamp_slug(timestamp: str) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})", timestamp or "")
    if match:
        y, mo, d, h, mi, s = match.groups()
        return f"{y}{mo}{d}_{h}{mi}{s}"
    return time.strftime("%Y%m%d_%H%M%S")


def _auto_output_path(report: ScoutReport, args: Any, env: dict[str, str] | None = None) -> Path | None:
    env_map = os.environ if env is None else env
    if getattr(args, "out", None):
        return Path(args.out)

    output_dir = getattr(args, "out_dir", None) or env_map.get(OUTPUT_DIR_ENV)
    if not output_dir:
        return None

    filename = f"{_domain_slug(report.url)}_{_timestamp_slug(report.timestamp)}{_report_extension(args)}"
    return Path(output_dir) / filename


def _collision_safe_output_path(path: Path, *, explicit: bool, force: bool) -> Path:
    if force or not path.exists():
        return path
    if explicit:
        raise FileExistsError(f"output exists; use --force to overwrite: {path}")
    parent = path.parent
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 1000):
        candidate = parent / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"could not choose a unique output path near: {path}")


def _validate_scout_inputs(url: object, ua: object, delay: object) -> tuple[str, ParseResult, Optional[float]]:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("유효하지 않은 URL")

    normalized_url = url.strip()
    parsed = urlparse(normalized_url)
    if parsed.scheme not in VALID_URL_SCHEMES or not parsed.netloc:
        raise ValueError("유효하지 않은 URL")

    if not isinstance(ua, str) or not ua.strip():
        raise ValueError("User-Agent는 비어 있을 수 없습니다")

    normalized_delay: Optional[float] = None
    if delay is not None:
        if isinstance(delay, bool) or not isinstance(delay, (int, float)):
            raise ValueError("delay는 0 이상의 숫자여야 합니다")
        normalized_delay = float(delay)
        if not math.isfinite(normalized_delay) or normalized_delay < 0:
            raise ValueError("delay는 0 이상의 숫자여야 합니다")

    return normalized_url, parsed, normalized_delay


def _parse_delay_arg(raw: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("delay는 0 이상의 숫자여야 합니다") from exc
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("delay는 0 이상의 숫자여야 합니다")
    return value


def scout(
    url: str,
    ua: str = DEFAULT_UA,
    delay: Optional[float] = None,
    progress: Callable[[str], None] = _noop_progress,
    *,
    llm_config: Optional[LLMConfig] = None,
    protocol_config: Optional[ProtocolConfig] = None,
    transport: str = "httpx",
    profile: Optional[BrowserProfile] = None,
    engage: bool = False,
    save_raw_dir: Optional[Path] = None,
    max_requests: Optional[int] = None,
    max_runtime: Optional[float] = None,
    browser_probe_enabled: bool = True,
    _llm_client: Any | None = None,
) -> ScoutReport:
    """v0.1 진단 전체 실행.

    progress: 단계 시작 시 호출되는 콜백(step_label: str). 기본은 무동작.
              CLI에서 --json이 아닐 때 stderr 출력 콜백을 주입한다.
    """
    url, parsed, delay = _validate_scout_inputs(url, ua, delay)
    scout_started = time.monotonic()
    host_url = f"{parsed.scheme}://{parsed.netloc}"
    target_path = parsed.path or "/"
    profile = profile or BrowserProfile()
    phase2_transport = profile.transport or transport or "httpx"

    # 임시 fetcher로 robots 먼저 (delay 결정에 필요)
    bootstrap_delay = delay if delay is not None else DEFAULT_DELAY
    fetcher = Fetcher(
        ua=ua,
        delay=bootstrap_delay,
        transport="httpx",
        max_requests=max_requests,
        max_runtime_seconds=max_runtime,
    )
    try:
        progress("robots.txt 가져오는 중...")
        robots = fetch_robots(fetcher, host_url, ua, target_path)

        # robots의 crawl-delay가 명시되면 그것을 사용
        effective_delay = (
            delay
            if delay is not None
            else robots.crawl_delay
            if (robots.parse_success and robots.crawl_delay)
            else DEFAULT_DELAY
        )
        fetcher.delay = effective_delay

        # 본 페이지 진단
        progress(f"본문 가져오는 중 (delay {effective_delay}초 준수)...")
        http, html = probe_http(fetcher, url)
        progress("프레임워크 마커 탐지 중...")
        frameworks = detect_frameworks(html)
        progress("차단/보안 검문 감지 중...")
        block = detect_gate(http, html, http.title)
        rendering = judge_rendering_v01(html, http, frameworks)
        progress("sitemap 후보 확인 중...")
        sitemaps = probe_sitemap_candidates(fetcher, host_url, robots.sitemaps)
        progress("리포트 생성 중...")

        # [머지] pro signals — API 등급화·GraphQL·페이지네이션·시간환산 (§3.5/§3.6)
        extra: dict[str, Any] = {}
        extra["boundary_signals"] = []
        extra["transport_trace"] = [
            TransportTrace(
                phase="phase1",
                transport="httpx",
                status_code=http.status_code,
                title=http.title,
                content_type=http.content_type,
                bytes=http.content_length,
                checkpoint_detected=block.access_restricted,
                detail="default transport",
            )
        ]
        if profile.summary.provided:
            extra["profile_summary"] = profile.summary
        phase1_boundary = (
            http.status_code == 429 or block.access_restricted or rendering.value == RenderMode.VERIFICATION_GATE.value
        )
        if phase1_boundary:
            extra["boundary_signals"].append(
                BoundarySignal(
                    source="http",
                    signal=f"http_{http.status_code}" if http.status_code else "access_gate",
                    severity="grey",
                    action="recorded",
                    detail="Phase 1 observed an access boundary with default transport",
                    target=url,
                )
            )

        # §3.3 제공자 식별 결과 저장 (리포트 표시용)
        if block.provider or block.is_unknown_mitigation:
            extra["block_detail"] = {
                "provider": block.provider,
                "is_unknown_mitigation": block.is_unknown_mitigation,
                "provider_signals": block.provider_signals,
            }
        try:
            import signals_pro as _sp

            extra["api_grades"] = _sp.grade_api_candidates(html or "")
            extra["graphql"] = _sp.detect_graphql(html or "")
            extra["pagination"] = _sp.detect_pagination(html or "")
            extra["selector_stability"] = _sp.assess_selector_stability(html or "")
            extra["encoding"] = _sp.diagnose_encoding(html or "", http.encoding)
            extra["official_paths"] = _sp.detect_official_paths(html or "", url)
        except Exception:
            pass

        # §3.5 HEAD 검증 — A/B급 API 후보 실제 확인
        if extra.get("api_grades"):
            progress("API 후보 HEAD 검증 중...")
            extra["api_head"] = verify_api_candidates_head(fetcher, host_url, extra["api_grades"])

        # §5 데이터 위치 요약 — evidence에서 구조화 정보 추출 (리포트 별도 칸용)
        for e in rendering.evidence:
            if "winner=" in e.text:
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
                if ds:
                    extra["data_summary"] = ds
                break

        # v0.4/v0.5 Playwright 2단계 — CSR/CSR_SUSPECTED/challenge이면 자동 실행.
        profile_phase2 = None
        profile_phase2_requested = phase1_boundary and should_run_profile_phase2(phase2_transport, profile, engage)
        remaining_requests = None if max_requests is None else max_requests - fetcher.requests_made
        remaining_runtime = None if max_runtime is None else max_runtime - (time.monotonic() - scout_started)
        budget_exhausted = (remaining_requests is not None and remaining_requests <= 0) or (
            remaining_runtime is not None and remaining_runtime <= 0
        )
        if profile_phase2_requested and budget_exhausted:
            extra["gate_status"] = "budget_exceeded"
            extra["boundary_signals"].append(
                BoundarySignal(
                    source="budget",
                    signal="request_or_runtime_budget_exceeded",
                    severity="black",
                    action="stopped",
                    detail="Engage Phase 2 was not attempted because the request/runtime budget was exhausted",
                    target=url,
                )
            )
        elif profile_phase2_requested:
            progress("Profile 2단계 transport 진단 중...")
            profile_phase2 = run_profile_phase2(
                url,
                ua=ua,
                delay=effective_delay,
                trigger=rendering.value,
                transport=phase2_transport,
                profile=profile,
                save_raw_dir=save_raw_dir,
                max_requests=remaining_requests,
                max_runtime=remaining_runtime,
            )
            extra["phase2_profile"] = profile_phase2
            extra["profile_summary"] = profile.summary
            extra["transport_trace"].append(
                TransportTrace(
                    phase="phase2",
                    transport=phase2_transport,
                    status_code=profile_phase2.status_code,
                    title=profile_phase2.rendered_title,
                    content_type=profile_phase2.rendered_content_type,
                    bytes=profile_phase2.rendered_html_length,
                    checkpoint_detected=not profile_phase2.checkpoint_cleared,
                    detail="profile transport",
                )
            )
            if profile_phase2.checkpoint_cleared:
                extra["gate_status"] = "profile_cleared"
                extra["boundary_signals"].append(
                    BoundarySignal(
                        source="transport",
                        signal="profile_transport_cleared",
                        severity="info",
                        action="proceeded",
                        detail=f"{phase2_transport} reached actual HTML with provided profile",
                        target=url,
                    )
                )
            else:
                extra["gate_status"] = profile_phase2.gate_status or GateStatus.RESTRICTED.value
                extra["boundary_signals"].append(
                    BoundarySignal(
                        source="transport",
                        signal="profile_transport_failed",
                        severity="grey",
                        action="recorded",
                        detail=profile_phase2.error or "profile transport did not clear access boundary",
                        target=url,
                    )
                )
            if profile_phase2.rsc_payload_candidates:
                extra["rsc_payload_candidates"] = profile_phase2.rsc_payload_candidates
                extra["data_candidates"] = {
                    "next_rsc": {
                        "push_count": profile_phase2.rsc_push_count,
                        "payload_candidates": profile_phase2.rsc_payload_candidates,
                    },
                    "api_candidates": [],
                }

        if profile_phase2 and profile_phase2.checkpoint_cleared:
            pass
        elif profile_phase2:
            extra["gate_status"] = profile_phase2.gate_status or GateStatus.RESTRICTED.value
        elif should_run_playwright_phase2(rendering):
            progress("Playwright 2단계 브라우저 진단 중...")
            phase2 = run_playwright_phase2(
                url,
                ua=ua,
                delay=effective_delay,
                trigger=rendering.value,
                phase1_html=html or "",
                phase1_status_code=http.status_code,
            )
            extra["phase2"] = phase2
            if rendering.value == RenderMode.VERIFICATION_GATE.value:
                extra["gate_status"] = phase2.gate_status or GateStatus.PHASE2_ERROR.value
        elif rendering.value == RenderMode.VERIFICATION_GATE.value:
            extra["gate_status"] = GateStatus.NOT_ATTEMPTED.value

        report = ScoutReport(
            url=url,
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            diagnostic_version=VERSION,
            diagnostic_ua=ua,
            delay_used=effective_delay,
            robots=robots,
            http=http,
            frameworks=frameworks,
            rendering_judgment=rendering,
            sitemap_candidates=sitemaps,
            extra_signals=extra,
        )
        _attach_llm_interpretation(report, llm_config, _llm_client)
        _attach_protocol(report, protocol_config)
        if browser_probe_enabled and _should_run_browser_probe(report, profile):
            progress("Browser probe 진단 중...")
            remaining_runtime = None if max_runtime is None else max_runtime - (time.monotonic() - scout_started)
            if remaining_runtime is not None and remaining_runtime <= 0:
                extra["browser_probe"] = {
                    "attempted": False,
                    "ok": False,
                    "target_url": url,
                    "error": "budget_exceeded_before_browser_probe",
                }
            else:
                probe_timeout = 12_000
                if remaining_runtime is not None:
                    probe_timeout = max(1_000, min(probe_timeout, int(remaining_runtime * 1000)))
                extra["browser_probe"] = run_browser_probe(
                    url,
                    ua=ua,
                    timeout_ms=probe_timeout,
                    artifact_dir=save_raw_dir,
                    save_artifacts=save_raw_dir is not None,
                    profile_or_session_used=profile.summary.provided,
                    chrome_executable=profile.chrome_executable,
                    chrome_user_data_dir=Path(profile.user_data_dir) if profile.user_data_dir else None,
                    chrome_profile_directory=profile.profile_directory,
                )
            _attach_protocol(report, protocol_config)
        return report
    finally:
        fetcher.close()


def _attach_protocol(
    report: ScoutReport,
    protocol_config: Optional[ProtocolConfig],
) -> None:
    config = protocol_config or ProtocolConfig()
    report.protocol = build_execution_protocol(report, config)


def _should_run_browser_probe(report: ScoutReport, profile: Optional[BrowserProfile] = None) -> bool:
    protocol = report.protocol
    if protocol is None:
        return False
    if (report.extra_signals or {}).get("browser_probe"):
        return False
    if profile and profile.summary.provided and profile.transport == "chrome_profile":
        return True
    return protocol.best_path == "manual_review" or protocol.pre_check.gate_status == GateStatus.RESTRICTED.value


def _attach_llm_interpretation(
    report: ScoutReport,
    llm_config: Optional[LLMConfig],
    _llm_client: Any | None = None,
) -> None:
    if not llm_config or not llm_config.enabled:
        return

    sanitized = sanitize_for_llm(report)
    metadata: list[dict[str, Any]] = []

    if llm_config.batch_mode:
        payload = build_llm_payload(sanitized, llm_config)
        raw, meta = call_llm(payload, llm_config, client=_llm_client)
        if meta:
            metadata.append(meta)
        interpretation = _interpret_llm_raw(raw, sanitized, llm_config)
    else:
        interpretation = LLMInterpretation(model_used=llm_config.model)
        payloads = build_llm_payload(sanitized, llm_config)
        for section in ("data_type", "strategy", "gate", "terms"):
            raw, meta = call_llm(payloads[section], llm_config, client=_llm_client)
            if meta:
                metadata.append(meta)
            partial = _interpret_llm_raw(raw, sanitized, llm_config)
            if partial is None:
                continue
            if partial.error:
                interpretation = partial
                break
            merge_interpretation(interpretation, partial)
        if not any(
            (
                interpretation.data_type,
                interpretation.strategy,
                interpretation.gate,
                interpretation.terms,
                interpretation.error,
            )
        ):
            interpretation = None

    if interpretation is None:
        return

    if interpretation.error is None:
        brief_payload = build_brief_payload(interpretation)
        brief_raw, brief_meta = call_llm(brief_payload, llm_config, client=_llm_client)
        if brief_meta:
            metadata.append(brief_meta)
        if brief_raw == "__RATE_LIMIT__":
            interpretation.error = "rate_limit"
        elif brief_raw == "__TIMEOUT__":
            interpretation.error = "timeout"
        elif brief_raw.startswith("__UNKNOWN__"):
            interpretation.error = "unknown"
        elif brief_raw and not detect_refusal(brief_raw):
            set_brief(interpretation, brief_raw.strip())

    attach_metadata(interpretation, llm_config, *metadata)
    report.llm_interpretation = interpretation


def _interpret_llm_raw(
    raw: str,
    sanitized: dict,
    llm_config: LLMConfig,
) -> Optional[LLMInterpretation]:
    if not raw:
        return None
    if raw == "__RATE_LIMIT__":
        return error_interpretation("rate_limit", llm_config.model)
    if raw == "__TIMEOUT__":
        return error_interpretation("timeout", llm_config.model)
    if raw.startswith("__UNKNOWN__"):
        return error_interpretation("unknown", llm_config.model)
    if detect_refusal(raw):
        interpretation = rule_based_fallback(sanitized)
        interpretation.model_used = interpretation.model_used or llm_config.model
        interpretation.error = "refusal"
        return interpretation
    interpretation = parse_llm_response(raw)
    interpretation.model_used = llm_config.model
    return interpretation


def report_to_json(r: ScoutReport) -> dict:
    def public_text(text: str) -> str:
        replacements = [
            ("anti-bot", "access control"),
            ("Anti-bot", "Access control"),
            ("ANTI-BOT", "ACCESS CONTROL"),
            ("Challenge", "Verification"),
            ("challenge", "verification"),
            ("CHALLENGE", "VERIFICATION"),
        ]
        out_text = text
        for old, new in replacements:
            out_text = out_text.replace(old, new)
        return out_text

    def preserves_identifier_strings(key: object) -> bool:
        if not isinstance(key, str):
            return False
        low = key.lower()
        return (
            low == "url"
            or low.endswith("_url")
            or low in {"target", "raw_artifact", "path", "redirect_chain"}
            or low.endswith("_path")
        )

    def public_json(value: Any, *, parent_key: object = None, preserve_strings: bool = False) -> Any:
        if hasattr(value, "to_dict") and callable(value.to_dict):
            return public_json(value.to_dict(), parent_key=parent_key, preserve_strings=preserve_strings)
        if is_dataclass(value):
            return public_json(asdict(cast(Any, value)), parent_key=parent_key, preserve_strings=preserve_strings)
        key_renames = {
            "challenge_passed": "verification_passed",
            "challenge_reason": "verification_reason",
        }
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                public_key = key_renames.get(k, public_text(k) if isinstance(k, str) else k)
                out[public_key] = public_json(
                    v,
                    parent_key=public_key,
                    preserve_strings=preserve_strings or preserves_identifier_strings(k),
                )
            return out
        if isinstance(value, list):
            return [public_json(v, parent_key=parent_key, preserve_strings=preserve_strings) for v in value]
        if isinstance(value, str):
            return value if preserve_strings else public_text(value)
        return value

    out = {
        "url": r.url,
        "timestamp": r.timestamp,
        "diagnostic_version": r.diagnostic_version,
        "diagnostic_ua": r.diagnostic_ua,
        "delay_used": r.delay_used,
        "robots": {
            "fetched": r.robots.fetched,
            "status_code": r.robots.status_code,
            "encoding_used": r.robots.encoding_used,
            "parse_success": r.robots.parse_success,
            "allowed_for_ua": r.robots.allowed_for_ua,
            "crawl_delay": r.robots.crawl_delay,
            "sitemaps": r.robots.sitemaps,
            "fallback_used": r.robots.fallback_used,
            "error": r.robots.error,
        },
        "http": {
            "final_url": r.http.final_url,
            "status_code": r.http.status_code,
            "redirect_chain": r.http.redirect_chain,
            "content_type": r.http.content_type,
            "content_length": r.http.content_length,
            "title": r.http.title,
            "meta_description": r.http.meta_description,
            "elapsed_ms": r.http.elapsed_ms,
        },
        "frameworks": [
            {"location": fw.location.value, "label": fw.label, "strength": fw.strength, "match_count": fw.match_count}
            for fw in r.frameworks
        ],
        "rendering_judgment": r.rendering_judgment.to_dict(),
        "sitemap_candidates": [
            {
                "url": sm.url,
                "discovered_from": sm.discovered_from,
                "head_status": sm.head_status,
                "head_content_type": sm.head_content_type,
                "likely_valid": sm.likely_valid,
                "validation_reason": sm.validation_reason,
            }
            for sm in r.sitemap_candidates
        ],
    }
    phase2 = (r.extra_signals or {}).get("phase2")
    if phase2:
        out["phase2"] = phase2.to_dict()
    phase2_profile = (r.extra_signals or {}).get("phase2_profile")
    if phase2_profile:
        out["phase2_profile"] = public_json(phase2_profile)
    browser_probe = (r.extra_signals or {}).get("browser_probe")
    if browser_probe:
        out["browser_probe"] = public_json(browser_probe)
    for key in ("boundary_signals", "transport_trace", "profile_summary", "data_candidates"):
        if key in (r.extra_signals or {}):
            out[key] = public_json((r.extra_signals or {}).get(key))
    gate_status = (r.extra_signals or {}).get("gate_status")
    if gate_status is not None:
        out["gate_status"] = gate_status
    if r.llm_interpretation is not None:
        out["llm_interpretation"] = r.llm_interpretation.to_dict()
    if r.protocol is not None:
        out["protocol"] = r.protocol.to_dict()
    return public_json(out)


def main():
    ap = ScouterArgumentParser(description=f"Crawl Scout Diagnostic v{VERSION}")
    ap.add_argument("url", help="진단할 URL (스키마 포함)")
    ap.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {VERSION} ({APP_PERSONA})",
    )
    ap.add_argument("--ua", default=DEFAULT_UA, help=f"User-Agent (기본: {DEFAULT_UA})")
    ap.add_argument(
        "--delay", type=_parse_delay_arg, default=None, help="요청 간 delay 초 (기본: robots crawl-delay 또는 2초)"
    )
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="JSON 출력")
    fmt.add_argument("--html", action="store_true", help="HTML 리포트 출력")
    ap.add_argument("--out", help="리포트를 파일로 직접 저장 (UTF-8)")
    ap.add_argument("--out-dir", help=f"자동 저장 폴더 ({OUTPUT_DIR_ENV}보다 우선)")
    ap.add_argument("--transport", choices=["httpx", "curl_cffi", "playwright"], default="httpx")
    ap.add_argument("--profile", help="browser profile JSON for Engage Phase 2")
    ap.add_argument("--save-raw", action="store_true", help="save raw HTML snapshots when available")
    ap.add_argument("--max-requests", type=int, default=None, help="request budget")
    ap.add_argument("--max-runtime", type=float, default=None, help="runtime budget in seconds")
    ap.add_argument("--engage", action="store_true", help="run profile/transport Engage Phase 2 when possible")
    ap.add_argument("--force", action="store_true", help="overwrite an explicit --out path if it already exists")
    ap.add_argument("--llm", action="store_true", help="LLM 해석 레이어 활성화")
    ap.add_argument(
        "--llm-model", default="claude-sonnet-4-20250514", help="LLM 모델명 (기본: claude-sonnet-4-20250514)"
    )
    proto = ap.add_mutually_exclusive_group()
    proto.add_argument(
        "--protocol", dest="protocol", action="store_true", default=True, help="실행 프로토콜 생성 (기본: 켜짐)"
    )
    proto.add_argument("--no-protocol", dest="protocol", action="store_false", help="실행 프로토콜 생성 끄기")
    probe = ap.add_mutually_exclusive_group()
    probe.add_argument(
        "--browser-probe",
        dest="browser_probe",
        action="store_true",
        default=True,
        help="manual_review/restricted 프로토콜에서 bounded browser probe 실행 (기본: 켜짐)",
    )
    probe.add_argument(
        "--no-browser-probe",
        dest="browser_probe",
        action="store_false",
        help="manual_review/restricted 프로토콜의 browser probe 실행 끄기",
    )
    ap.add_argument("--agent-prompt", action="store_true", help="프로토콜 JSON을 포함한 코딩 에이전트용 프롬프트 포함")
    ap.add_argument("--verbose", action="store_true", help="디버그 로그")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # 진행 표시: --json이 아닐 때만 stderr로 단계 출력.
    # stderr를 쓰는 이유 — stdout(리포트 본문/JSON)과 섞이지 않게 하기 위함.
    if args.json:
        progress = _noop_progress
    else:

        def progress(step: str) -> None:
            print(f"  {_progress_label(step)}", file=sys.stderr, flush=True)

    try:
        _validate_scout_inputs(args.url, args.ua, args.delay)
        if not args.json:
            _print_cli_intro()

        profile = load_profile(args.profile)
        transport = profile.transport or args.transport
        raw_dir = None
        if args.save_raw:
            raw_dir = Path(args.out_dir) if args.out_dir else (Path(args.out).parent if args.out else Path("run_output"))
        llm_config = LLMConfig(enabled=True, model=args.llm_model) if args.llm else None
        protocol_config = ProtocolConfig(
            enabled=args.protocol,
            agent_prompt_enabled=args.agent_prompt,
        )
        report = scout(
            args.url,
            ua=args.ua,
            delay=args.delay,
            progress=progress,
            llm_config=llm_config,
            protocol_config=protocol_config,
            transport=transport,
            profile=profile,
            engage=args.engage,
            save_raw_dir=raw_dir,
            max_requests=args.max_requests,
            max_runtime=args.max_runtime,
            browser_probe_enabled=args.browser_probe,
        )
        phase2_note = _phase2_playwright_note(report)
        if phase2_note:
            print(phase2_note, file=sys.stderr)
    except ValueError as e:
        if "유효하지 않은 URL" in str(e):
            _print_cli_error("Error: 유효하지 않은 URL입니다", verbose=args.verbose)
        else:
            _print_cli_error(f"Error: 진단 실패: {e}", verbose=args.verbose)
        sys.exit(1)
    except ModuleNotFoundError as e:
        if e.name == "curl_cffi":
            _print_cli_error(
                "Error: curl_cffi transport requested but package is not installed",
                verbose=args.verbose,
            )
        elif e.name in {"httpx", "protego", "selectolax", "brotli", "zstandard"}:
            _print_cli_error(
                "Error: 필수 패키지 누락. pip install -r requirements.txt",
                verbose=args.verbose,
            )
        else:
            _print_cli_error(f"Error: 필수 패키지 누락: {e.name}", verbose=args.verbose)
        sys.exit(1)
    except Exception as e:
        if _is_network_error(e):
            _print_cli_error("Error: 사이트에 접속할 수 없습니다", verbose=args.verbose)
        else:
            _print_cli_error(
                f"Error: 진단 실패: {type(e).__name__}: {e}",
                verbose=args.verbose,
            )
        sys.exit(1)

    if args.json:
        rendered = json.dumps(report_to_json(report), ensure_ascii=False, indent=2)
    elif args.html:
        rendered = format_html_report(report)
    else:
        rendered = format_report(report)

    out_path = _auto_output_path(report, args)
    if out_path:
        try:
            out_path = _collision_safe_output_path(out_path, explicit=bool(args.out), force=args.force)
        except FileExistsError as e:
            _print_cli_error(f"Error: {e}", verbose=args.verbose)
            sys.exit(1)
        if out_path.parent and str(out_path.parent) != ".":
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)

    done = _cli_completion_message(args, out_path)
    if done:
        print("", file=sys.stderr)
        print(done, file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
