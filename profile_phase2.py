"""Profile-based Engage Phase 2 diagnostics."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from detection import detect_gate
from fetcher import Fetcher, probe_http
from profile_io import BrowserProfile
from rendering import detect_frameworks, judge_rendering_v01
from rsc_payloads import extract_rsc_payload_candidates, rsc_push_count
from schemas import GateStatus, ProfilePhase2Result


def should_run_profile_phase2(transport: str, profile: BrowserProfile, engage: bool) -> bool:
    if transport == "playwright":
        return False
    if transport == "chrome_profile":
        return bool(profile.summary.provided)
    return bool(profile.summary.provided or transport == "curl_cffi" or (engage and transport != "httpx"))


def run_profile_phase2(
    url: str,
    *,
    ua: str,
    delay: float,
    trigger: str,
    transport: str,
    profile: BrowserProfile,
    save_raw_dir: Optional[Path] = None,
    max_requests: Optional[int] = None,
    max_runtime: Optional[float] = None,
) -> ProfilePhase2Result:
    started = time.time()
    if transport == "chrome_profile":
        return _run_chrome_profile_phase2(
            url,
            ua=ua,
            delay=delay,
            trigger=trigger,
            profile=profile,
            save_raw_dir=save_raw_dir,
            started=started,
        )
    effective_ua = profile.user_agent or ua
    fetcher = Fetcher(
        ua=effective_ua,
        delay=delay,
        transport=transport,
        headers=profile.headers,
        cookies=profile.cookies,
        max_requests=max_requests,
        max_runtime_seconds=max_runtime,
    )
    try:
        http, html = probe_http(fetcher, url)
        frameworks = detect_frameworks(html)
        judgment = judge_rendering_v01(html, http, frameworks)
        gate = detect_gate(http, html, http.title)
        checkpoint_detected = bool(gate.access_restricted)
        status_ok = 200 <= http.status_code < 300
        html_like = "html" in (http.content_type or "").lower() or "<html" in (html or "").lower()
        checkpoint_cleared = status_ok and html_like and not checkpoint_detected
        gate_status = GateStatus.PASSED.value if checkpoint_cleared else GateStatus.RESTRICTED.value
        raw_artifact, raw_artifact_saved, raw_artifact_save_reason = _write_profile_raw_html(
            html or "",
            save_raw_dir,
            url,
            profile=profile,
        )
        candidates = extract_rsc_payload_candidates(html or "")
        return ProfilePhase2Result(
            attempted=True,
            trigger=trigger,
            transport=transport,
            profile_used=profile.summary.provided,
            ok=checkpoint_cleared,
            checkpoint_cleared=checkpoint_cleared,
            elapsed_ms=int((time.time() - started) * 1000),
            status_code=http.status_code,
            rendered_url=http.final_url,
            rendered_html_length=len(html or ""),
            rendered_title=http.title,
            rendered_content_type=http.content_type,
            gate_status=gate_status,
            rendered_frameworks=frameworks,
            rendered_judgment=judgment,
            rsc_push_count=rsc_push_count(html or ""),
            rsc_payload_candidates=candidates,
            raw_artifact=raw_artifact,
            raw_artifact_saved=raw_artifact_saved,
            raw_artifact_save_reason=raw_artifact_save_reason,
        )
    except Exception as exc:
        return ProfilePhase2Result(
            attempted=True,
            trigger=trigger,
            transport=transport,
            profile_used=profile.summary.provided,
            ok=False,
            checkpoint_cleared=False,
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=int((time.time() - started) * 1000),
            gate_status=GateStatus.PHASE2_ERROR.value,
        )
    finally:
        fetcher.close()


def _run_chrome_profile_phase2(
    url: str,
    *,
    ua: str,
    delay: float,
    trigger: str,
    profile: BrowserProfile,
    save_raw_dir: Optional[Path],
    started: float,
) -> ProfilePhase2Result:
    context = None
    try:
        from playwright.sync_api import sync_playwright

        if delay and delay > 0:
            time.sleep(delay)
        with sync_playwright() as pw:
            launch_kwargs: dict[str, Any] = {
                "user_data_dir": str(profile.user_data_dir),
                "headless": False,
            }
            if profile.chrome_executable:
                launch_kwargs["executable_path"] = profile.chrome_executable
            args = []
            if profile.profile_directory:
                args.append(f"--profile-directory={profile.profile_directory}")
            if args:
                launch_kwargs["args"] = args
            context = pw.chromium.launch_persistent_context(**launch_kwargs)
            page = context.new_page()
            response = page.goto(url, wait_until="networkidle", timeout=30_000)
            page.wait_for_timeout(1_500)
            html = page.content()
            title = page.title()
            rendered_url = page.url
            headers = response.headers if response is not None else {}
            status_code = response.status if response is not None else None
            if status_code is None:
                status_code = 200
            frameworks = detect_frameworks(html)
            content_length = len((html or "").encode("utf-8"))
            judgment = judge_rendering_v01(
                html,
                _HttpLike(rendered_url, status_code, headers, title, content_length),
                frameworks,
            )
            gate = detect_gate(_HttpLike(rendered_url, status_code, headers, title, content_length), html, title)
            checkpoint_detected = bool(gate.access_restricted)
            status_ok = 200 <= status_code < 300
            html_like = "html" in (headers.get("content-type") or "").lower() or "<html" in (html or "").lower()
            checkpoint_cleared = status_ok and html_like and not checkpoint_detected
            gate_status = GateStatus.PASSED.value if checkpoint_cleared else GateStatus.RESTRICTED.value
            raw_artifact, raw_artifact_saved, raw_artifact_save_reason = _write_profile_raw_html(
                html,
                save_raw_dir,
                url,
                profile=profile,
            )
            candidates = extract_rsc_payload_candidates(html)
            return ProfilePhase2Result(
                attempted=True,
                trigger=trigger,
                transport="chrome_profile",
                profile_used=True,
                ok=checkpoint_cleared,
                checkpoint_cleared=checkpoint_cleared,
                elapsed_ms=int((time.time() - started) * 1000),
                status_code=status_code,
                rendered_url=rendered_url,
                rendered_html_length=len(html or ""),
                rendered_title=title,
                rendered_content_type=headers.get("content-type"),
                gate_status=gate_status,
                rendered_frameworks=frameworks,
                rendered_judgment=judgment,
                rsc_push_count=rsc_push_count(html or ""),
                rsc_payload_candidates=candidates,
                raw_artifact=raw_artifact,
                raw_artifact_saved=raw_artifact_saved,
                raw_artifact_save_reason=raw_artifact_save_reason,
            )
    except Exception as exc:
        return ProfilePhase2Result(
            attempted=True,
            trigger=trigger,
            transport="chrome_profile",
            profile_used=True,
            ok=False,
            checkpoint_cleared=False,
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=int((time.time() - started) * 1000),
            gate_status=GateStatus.PHASE2_ERROR.value,
        )
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass


class _HttpLike:
    def __init__(
        self,
        final_url: str,
        status_code: int,
        headers: dict[str, str],
        title: str | None,
        content_length: int,
    ):
        self.final_url = final_url
        self.status_code = status_code
        self.response_headers = headers
        self.title = title
        self.content_type = headers.get("content-type")
        self.content_length = content_length


def _safe_slug(url: str) -> str:
    parsed = urlparse(url or "")
    visible_part = f"{parsed.netloc}{parsed.path}" if parsed.netloc else parsed.path
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", visible_part).strip("_") or "target"
    digest = hashlib.sha256((url or "").encode("utf-8")).hexdigest()[:10]
    return f"{slug[:80]}_{digest}"


def _write_profile_raw_html(
    html: str,
    save_raw_dir: Optional[Path],
    url: str,
    *,
    profile: BrowserProfile,
) -> tuple[Optional[str], bool, str]:
    if save_raw_dir is None:
        return None, False, "disabled_no_save_raw"
    if profile.summary.provided:
        return None, False, "disabled_profile_or_session_context"
    raw_dir = save_raw_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{_safe_slug(url)}.html"
    raw_path.write_text(html or "", encoding="utf-8")
    return str(raw_path), True, "saved"
