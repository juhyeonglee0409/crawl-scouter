"""Professional plain text report formatting."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from schemas import BestPath, GateStatus, PlaywrightPhase2Result, RenderMode, ScoutReport

HEADER_LINE = "━" * 24
SECTION_LINE = "─" * 30


def _public_text(text: str) -> str:
    replacements = [
        ("blocked_challenge", "verification_gate"),
        ("anti-bot", "access control"),
        ("Anti-bot", "Access control"),
        ("ANTI-BOT", "ACCESS CONTROL"),
        ("Challenge", "Verification"),
        ("challenge", "verification"),
        ("CHALLENGE", "VERIFICATION"),
        ("Preflight", "Scout"),
        ("preflight", "scouter"),
    ]
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def _kv(label: str, value: object) -> str:
    return f"{label + ':':<11}{value}"


def _section(title: str) -> str:
    return f"─ {title} {SECTION_LINE}"


def _one_line(value: object, limit: int = 96) -> str:
    text = re.sub(r"\s+", " ", "" if value is None else str(value)).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _phase2(report: ScoutReport) -> PlaywrightPhase2Result | None:
    value = (report.extra_signals or {}).get("phase2")
    return value if isinstance(value, PlaywrightPhase2Result) else None


def _profile_phase2(report: ScoutReport) -> Any | None:
    return (report.extra_signals or {}).get("phase2_profile")


def _rsc_payload_candidates(report: ScoutReport) -> list[Any]:
    value = (report.extra_signals or {}).get("rsc_payload_candidates")
    if value:
        return list(value)
    phase2 = _profile_phase2(report)
    if phase2:
        return list(getattr(phase2, "rsc_payload_candidates", None) or [])
    return []


def _rsc_summary(report: ScoutReport) -> str:
    candidates = _rsc_payload_candidates(report)
    if not candidates:
        return "none"
    rows = sum(int(getattr(item, "rows", 0) or 0) for item in candidates)
    labels = []
    for item in candidates[:5]:
        label = getattr(item, "classification", None) or "rsc_payload"
        count = getattr(item, "rows", None)
        labels.append(f"{label} ({count} rows)" if count is not None else label)
    total = f"{rows} rows" if rows else "row count unknown"
    return f"{len(candidates)} candidate{'s' if len(candidates) != 1 else ''}; {total}; " + ", ".join(labels)


def _gate_status(report: ScoutReport) -> str:
    phase2 = _phase2(report)
    if phase2 and phase2.gate_status:
        return phase2.gate_status
    extra_status = (report.extra_signals or {}).get("gate_status")
    if isinstance(extra_status, str) and extra_status:
        return extra_status
    if report.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value:
        return GateStatus.RESTRICTED.value
    return GateStatus.NONE.value


def _gate_description(status: str, gate_detected: bool) -> str:
    if status == GateStatus.NONE.value and not gate_detected:
        return "No access gate detected"
    if status == GateStatus.PASSED.value:
        return "Browser verification passed"
    if status == GateStatus.RESTRICTED.value:
        return "Access gate remained"
    if status == GateStatus.NOT_ATTEMPTED.value:
        return "Browser verification was not attempted"
    if status == GateStatus.PHASE2_ERROR.value:
        return "Browser verification attempt failed"
    return "Access gate detected"


def _provider(report: ScoutReport) -> str:
    detail = (report.extra_signals or {}).get("block_detail") or {}
    provider = detail.get("provider")
    if provider:
        return str(provider)
    if detail.get("is_unknown_mitigation"):
        return "Unknown access control"
    return "none"


def _browser_result(report: ScoutReport) -> str | None:
    phase2 = _phase2(report)
    if not phase2:
        return None
    status = phase2.gate_status
    if status == GateStatus.PASSED.value:
        return "passed (rendered content available)"
    if status == GateStatus.RESTRICTED.value:
        return "not passed (access gate remained)"
    if status == GateStatus.NOT_ATTEMPTED.value:
        return "not attempted (browser dependency unavailable)"
    if status == GateStatus.PHASE2_ERROR.value:
        return "error (browser attempt failed)"
    if phase2.ok:
        return "completed (rendered page inspected)"
    return "failed (browser attempt unavailable)"


def _profile_result(report: ScoutReport) -> str | None:
    phase2 = _profile_phase2(report)
    if not phase2:
        return None
    transport = getattr(phase2, "transport", None) or "profile"
    if getattr(phase2, "checkpoint_cleared", False):
        return f"passed ({transport} reached actual HTML)"
    status = getattr(phase2, "gate_status", None) or "profile_failed"
    return f"not passed ({transport}; {status})"


def _render_type(value: str) -> str:
    low = (value or "").lower()
    if "verification_gate" in low:
        return "Verification gate"
    if "ssr_full" in low:
        return "SSR full"
    if "ssr_partial" in low:
        return "SSR partial"
    if "ssr_hydrated" in low:
        return "SSR hydrated"
    if "static_html" in low:
        return "Static HTML"
    if "csr_suspected" in low:
        return "CSR suspected"
    if "csr" in low:
        return "CSR"
    if "hydration" in low:
        return "Hydration data missing"
    return "Unknown"


def _frameworks(report: ScoutReport) -> str:
    if not report.frameworks:
        return "none"
    return ", ".join(fw.label for fw in report.frameworks[:3])


def _robots_status(report: ScoutReport) -> str:
    robots = report.robots
    if not robots.fetched:
        return f"unavailable — {_one_line(robots.error or 'request failed')}"
    if robots.allowed_for_ua is True:
        if robots.status_code and 400 <= robots.status_code < 500 and robots.status_code != 429:
            return f"allowed — robots 기준 제한 신호 없음 (HTTP {robots.status_code})"
        return "allowed"
    if robots.allowed_for_ua is False:
        detail = _one_line(robots.error or f"HTTP {robots.status_code}")
        return f"disallowed — {detail}"
    if robots.status_code == 429:
        return "unavailable — HTTP 429 (rate limit/verification)"
    if robots.status_code and 500 <= robots.status_code < 600:
        return f"unavailable — HTTP {robots.status_code} server error"
    if not robots.parse_success:
        return f"unavailable — {_one_line(robots.error or 'parse failed')}"
    return "unknown"


def _sitemap_summary(report: ScoutReport) -> str:
    candidates = report.sitemap_candidates or []
    valid = [item for item in candidates if item.likely_valid]
    if valid:
        return f"found ({len(valid)} valid candidate{'s' if len(valid) != 1 else ''})"
    if candidates:
        reason = next((item.validation_reason for item in candidates if item.validation_reason), "")
        suffix = f" — {_one_line(reason)}" if reason else ""
        return f"not found (candidate rejected{suffix})"
    return "not found"


def _usable_api_candidates(report: ScoutReport) -> list[Any]:
    candidates = (report.extra_signals or {}).get("api_grades") or []
    out = []
    for item in candidates:
        if getattr(item, "grade", None) not in ("A", "B"):
            continue
        if getattr(item, "usable_for_collection", True) is False:
            continue
        out.append(item)
    return out


def _confirmed_api_count(report: ScoutReport) -> int:
    heads = (report.extra_signals or {}).get("api_head") or []
    return sum(1 for item in heads if getattr(item, "verification", None) == "confirmed")


def _browser_api_count(report: ScoutReport) -> int:
    phase2 = _phase2(report)
    return len(phase2.observed_apis) if phase2 else 0


def _api_summary(report: ScoutReport) -> str:
    candidates = _usable_api_candidates(report)
    confirmed = _confirmed_api_count(report)
    browser_observed = _browser_api_count(report)
    parts = []
    if candidates:
        parts.append(f"{len(candidates)} candidate{'s' if len(candidates) != 1 else ''}")
    if confirmed:
        parts.append(f"{confirmed} confirmed")
    if browser_observed:
        parts.append(f"{browser_observed} browser-observed")
    return "; ".join(parts) if parts else "none"


def _parse_sample_keys(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        text = str(value)
        quoted = re.findall(r"['\"]([^'\"]+)['\"]", text)
        raw = quoted if quoted else [part.strip() for part in text.split(",")]
    return [key.strip().strip("[]'\" ") for key in raw if key.strip().strip("[]'\" ")]


def _data_summary(report: ScoutReport) -> str:
    rsc = _rsc_payload_candidates(report)
    if rsc:
        keys = []
        for item in rsc:
            for key in getattr(item, "keys", []) or []:
                if key not in keys:
                    keys.append(key)
        parts = ["Next.js RSC payload", _rsc_summary(report)]
        if keys:
            parts.append("keys: " + ", ".join(keys[:6]))
        return "; ".join(parts)
    data = (report.extra_signals or {}).get("data_summary") or {}
    if not data:
        return "not found"
    winner = data.get("winner") or "detected source"
    length = data.get("array_length")
    keys = _parse_sample_keys(data.get("sample_keys"))
    parts = [str(winner)]
    if length:
        parts.append(f"{length} items")
    if keys:
        parts.append("keys: " + ", ".join(keys[:6]))
    return "; ".join(parts)


def _best_path(report: ScoutReport) -> tuple[str, str]:
    if report.protocol:
        reason = _reason_from_trace(report.protocol.best_path_trace)
        return report.protocol.best_path, reason

    profile_phase2 = _profile_phase2(report)
    if profile_phase2 and getattr(profile_phase2, "checkpoint_cleared", False) and _rsc_payload_candidates(report):
        return BestPath.RSC_PAYLOAD.value, "profile transport reached HTML with RSC payload candidates"

    phase2 = _phase2(report)
    gate_status = _gate_status(report)
    if gate_status in (GateStatus.RESTRICTED.value, GateStatus.NOT_ATTEMPTED.value, GateStatus.PHASE2_ERROR.value):
        return BestPath.MANUAL_REVIEW.value, "access gate requires manual confirmation"
    if any(item.likely_valid for item in report.sitemap_candidates):
        return BestPath.SITEMAP_FIRST.value, "valid sitemap candidate found"
    if phase2 and phase2.gate_status == GateStatus.PASSED.value and phase2.observed_apis:
        return BestPath.API_DIRECT.value, "browser observed a usable API"
    if _confirmed_api_count(report) or _usable_api_candidates(report):
        return BestPath.API_DIRECT.value, "usable API candidate found"
    if report.rendering_judgment.value in (
        RenderMode.SSR_FULL.value,
        RenderMode.SSR_PARTIAL.value,
        RenderMode.STATIC_HTML.value,
    ):
        return BestPath.REQUESTS.value, "initial HTML contains collectible content"
    if phase2 and phase2.ok:
        return BestPath.PLAYWRIGHT.value, "rendered DOM contains collectible content"
    return BestPath.PLAYWRIGHT.value, "browser rendering is needed"


def _reason_from_trace(trace: list[str]) -> str:
    if not trace:
        return "selected from diagnostic signals"
    text = trace[0]
    if ":" in text:
        text = text.split(":", 1)[1]
    return _one_line(text.strip() or "selected from diagnostic signals")


def _first_api_url(report: ScoutReport) -> str | None:
    phase2 = _phase2(report)
    if phase2 and phase2.observed_apis:
        return phase2.observed_apis[0].url
    candidates = _usable_api_candidates(report)
    if candidates:
        return urljoin(report.url, str(getattr(candidates[0], "url", "")))
    if report.protocol and report.protocol.connection_test:
        return report.protocol.connection_test.url
    return None


def _next_steps(report: ScoutReport, best_path: str) -> list[str]:
    if best_path == BestPath.RSC_PAYLOAD.value:
        return [
            "Fetch the HTML with the approved profile transport.",
            "Extract self.__next_f.push payload arrays from the response.",
            "Write raw HTML only when --save-raw is enabled and store structured payload rows separately.",
        ]
    if best_path == BestPath.API_DIRECT.value:
        api_url = _first_api_url(report)
        first = f"Test the API endpoint: {api_url}" if api_url else "Test the most likely API endpoint."
        return [
            first,
            "Confirm pagination and total count before bulk collection.",
            "Store a small sample and verify fields, nulls, and duplicates.",
        ]
    if best_path == BestPath.SITEMAP_FIRST.value:
        return [
            "Validate the sitemap response as XML before collecting URLs.",
            "Extract detail-page URLs and run a small sample fetch.",
            "Apply the site delay and verify row counts after collection.",
        ]
    if best_path == BestPath.REQUESTS.value:
        return [
            "Fetch the HTML with the configured delay.",
            "Parse the repeated data block or table from the response.",
            "Compare a sample against the page to catch missing fields.",
        ]
    if best_path == BestPath.PLAYWRIGHT.value:
        return [
            "Render the page in a browser and wait for the data container.",
            "Capture same-origin JSON calls during rendering.",
            "Use DOM extraction only if no stable API appears.",
        ]
    return [
        "Open the page in a normal browser session and confirm access.",
        "Ask for an approved session, official API, sitemap, or export path.",
        "Rerun Scouter after access conditions are clarified.",
    ]


def format_report(r: ScoutReport) -> str:
    phase2 = _phase2(r)
    profile_phase2 = _profile_phase2(r)
    gate_detected = r.rendering_judgment.value == RenderMode.VERIFICATION_GATE.value
    gate_status = _gate_status(r)
    best_path, reason = _best_path(r)
    title = r.http.title or r.http.content_type or "no title"

    lines = [
        f"━━ Crawl Scout Report {HEADER_LINE}",
        "",
        _kv("URL", r.url),
        _kv("Date", r.timestamp),
        _kv("Agent", r.diagnostic_ua),
        _kv("Delay", f"{r.delay_used:g}s"),
        "",
        _section("Access"),
        _kv("Status", f"{r.http.status_code} ({_one_line(title, 72)})"),
        _kv("Gate", f"{gate_status} — {_gate_description(gate_status, gate_detected)}"),
        _kv("Provider", _provider(r)),
    ]

    browser_result = _browser_result(r)
    profile_result = _profile_result(r)
    if profile_result:
        lines.extend(
            [
                "",
                _section("Profile transport"),
                _kv("Result", profile_result),
            ]
        )
        if profile_phase2 and getattr(profile_phase2, "status_code", None) is not None:
            lines.append(_kv("Status", getattr(profile_phase2, "status_code")))
        if profile_phase2 and getattr(profile_phase2, "rendered_title", None):
            lines.append(_kv("Title", _one_line(getattr(profile_phase2, "rendered_title"), 72)))
        lines.append(_kv("RSC", _rsc_summary(r)))

    if browser_result:
        lines.extend(
            [
                "",
                _section("Browser attempt"),
                _kv("Result", browser_result),
            ]
        )
        if phase2 and phase2.status_code is not None:
            lines.append(_kv("Status", phase2.status_code))
        if phase2 and phase2.rendered_title:
            lines.append(_kv("Title", _one_line(phase2.rendered_title, 72)))

    lines.extend(
        [
            "",
            _section("Rendering"),
            _kv("Type", _render_type(r.rendering_judgment.value)),
            _kv("Framework", _frameworks(r)),
            "",
            _section("Robots"),
            _kv("Status", _robots_status(r)),
            "",
            _section("Data signals"),
            _kv("Sitemap", _sitemap_summary(r)),
            _kv("API", _api_summary(r)),
            _kv("RSC", _rsc_summary(r)),
            _kv("Data", _data_summary(r)),
            "",
            _section("Recommendation"),
            _kv("Best path", best_path),
            _kv("Reason", reason),
            "Next steps:",
        ]
    )

    for idx, step in enumerate(_next_steps(r, best_path), start=1):
        lines.append(f"  {idx}. {step}")

    return _public_text("\n".join(lines).rstrip())
