"""Bounded Playwright browser probe for manual_review/restricted targets."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from schemas import DEFAULT_UA

BROWSER_PROBE_TIMEOUT_MS = 12_000
BROWSER_PROBE_SETTLE_MS = 1_500
VISIBLE_TEXT_LIMIT = 700
CANDIDATE_LIMIT = 20

CHECKPOINT_RE = re.compile(
    r"security checkpoint|just a moment|checking your browser|access denied|attention required|vercel security",
    re.IGNORECASE,
)
CAPTCHA_RE = re.compile(r"captcha|recaptcha|hcaptcha|cf-turnstile|turnstile", re.IGNORECASE)
LOGIN_RE = re.compile(r"log in|login|sign in|signin|password|email address|account", re.IGNORECASE)
RATE_LIMIT_RE = re.compile(r"rate limit|too many requests|http 429|429", re.IGNORECASE)
URL_CANDIDATE_RE = re.compile(
    r"rank|ranking|category|categories|channel|channels|follower|followers|chzzk|naverchzzk|game|lol|moba",
    re.IGNORECASE,
)
SENSITIVE_QUERY_RE = re.compile(r"token|secret|session|cookie|auth|key|password|csrf", re.IGNORECASE)


def run_browser_probe(
    url: str,
    *,
    ua: str = DEFAULT_UA,
    timeout_ms: int = BROWSER_PROBE_TIMEOUT_MS,
    settle_ms: int = BROWSER_PROBE_SETTLE_MS,
    artifact_dir: Optional[Path] = None,
    save_artifacts: bool = False,
    save_raw_html: bool = True,
    profile_or_session_used: bool = False,
    chrome_executable: Optional[str] = None,
    chrome_user_data_dir: Optional[Path] = None,
    chrome_profile_directory: Optional[str] = None,
) -> dict[str, Any]:
    """Open a bounded browser diagnostic without solving login/CAPTCHA gates."""
    started = time.time()
    effective_artifact_dir = artifact_dir if save_artifacts else None
    result: dict[str, Any] = {
        "attempted": True,
        "ok": False,
        "target_url": _sanitize_url(url),
        "rendered_url": None,
        "status_code": None,
        "title": None,
        "html_length": None,
        "screenshot_artifact": None,
        "raw_artifact": None,
        "browser_probe_artifacts_allowed": effective_artifact_dir is not None,
        "browser_probe_screenshot_saved": False,
        "browser_probe_screenshot_save_reason": _screenshot_save_reason(
            effective_artifact_dir,
            profile_or_session_used=profile_or_session_used,
        ),
        "browser_probe_raw_saved": False,
        "browser_probe_raw_save_reason": _raw_html_save_reason(
            effective_artifact_dir,
            save_raw_html=save_raw_html,
            profile_or_session_used=profile_or_session_used,
        ),
        "visible_text_sample": "",
        "candidate_links": [],
        "candidate_forms": [],
        "candidate_buttons": [],
        "checkpoint_detected": False,
        "captcha_detected": False,
        "login_required_likely": False,
        "rate_limited": False,
        "visible_content_likely": False,
        "url_resolution_needed": _is_broad_url(url),
        "url_candidates": [],
        "profile_or_session_likely_needed": False,
        "elapsed_ms": None,
        "error": None,
    }

    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except Exception as e:
        result.update(
            {
                "attempted": False,
                "error": f"playwright_unavailable:{type(e).__name__}: {e}",
                "elapsed_ms": int((time.time() - started) * 1000),
            }
        )
        return result

    browser = None
    context = None
    try:
        with sync_playwright() as pw:
            if chrome_user_data_dir is not None:
                launch_kwargs: dict[str, Any] = {
                    "user_data_dir": str(chrome_user_data_dir),
                    "headless": False,
                }
                if chrome_executable:
                    launch_kwargs["executable_path"] = chrome_executable
                args = []
                if chrome_profile_directory:
                    args.append(f"--profile-directory={chrome_profile_directory}")
                if args:
                    launch_kwargs["args"] = args
                context = pw.chromium.launch_persistent_context(**launch_kwargs)
            else:
                browser = pw.chromium.launch(headless=True)
                context = browser.new_context(user_agent=ua)
            page = context.new_page()
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if settle_ms > 0:
                page.wait_for_timeout(settle_ms)

            rendered_url = page.url
            title = page.title()
            html = page.content()
            text_sample = _visible_text_sample(page)
            status_code = response.status if response is not None else None
            screenshot_path, screenshot_saved, screenshot_save_reason = _write_screenshot(
                page,
                effective_artifact_dir,
                url,
                profile_or_session_used=profile_or_session_used,
            )
            raw_path, raw_saved, raw_save_reason = _write_raw_html(
                html,
                effective_artifact_dir,
                url,
                save_raw_html=save_raw_html,
                profile_or_session_used=profile_or_session_used,
            )
            candidates = _extract_candidates(page, rendered_url)

            combined_text = " ".join([title or "", text_sample or "", html[:2500]])
            checkpoint_detected = bool(CHECKPOINT_RE.search(combined_text))
            captcha_detected = bool(CAPTCHA_RE.search(combined_text))
            login_required_likely = bool(LOGIN_RE.search(combined_text)) or _forms_include_password(
                candidates["forms"]
            )
            rate_limited = status_code == 429 or bool(RATE_LIMIT_RE.search(combined_text))
            visible_content_likely = _visible_content_likely(
                text_sample=text_sample,
                candidates=candidates,
                checkpoint_detected=checkpoint_detected,
                captcha_detected=captcha_detected,
                login_required_likely=login_required_likely,
                rate_limited=rate_limited,
            )

            result.update(
                {
                    "ok": True,
                    "rendered_url": _sanitize_url(rendered_url),
                    "status_code": status_code,
                    "title": _clip(title, 160),
                    "html_length": len(html.encode("utf-8")),
                    "screenshot_artifact": str(screenshot_path) if screenshot_path else None,
                    "raw_artifact": str(raw_path) if raw_path else None,
                    "browser_probe_artifacts_allowed": effective_artifact_dir is not None,
                    "browser_probe_screenshot_saved": screenshot_saved,
                    "browser_probe_screenshot_save_reason": screenshot_save_reason,
                    "browser_probe_raw_saved": raw_saved,
                    "browser_probe_raw_save_reason": raw_save_reason,
                    "visible_text_sample": _clip(text_sample, VISIBLE_TEXT_LIMIT),
                    "candidate_links": candidates["links"],
                    "candidate_forms": candidates["forms"],
                    "candidate_buttons": candidates["buttons"],
                    "checkpoint_detected": checkpoint_detected,
                    "captcha_detected": captcha_detected,
                    "login_required_likely": login_required_likely,
                    "rate_limited": rate_limited,
                    "visible_content_likely": visible_content_likely,
                    "url_resolution_needed": _is_broad_url(url),
                    "url_candidates": _url_candidates(candidates["links"], url),
                    "profile_or_session_likely_needed": any(
                        [checkpoint_detected, captcha_detected, login_required_likely, rate_limited]
                    ),
                    "elapsed_ms": int((time.time() - started) * 1000),
                }
            )
            return result
    except PlaywrightTimeoutError as e:
        result.update({"error": f"playwright_timeout:{type(e).__name__}: {e}"})
    except Exception as e:
        result.update({"error": f"playwright_error:{type(e).__name__}: {e}"})
    finally:
        try:
            if context is not None:
                context.close()
            if browser is not None:
                browser.close()
        except Exception:
            pass

    result["elapsed_ms"] = int((time.time() - started) * 1000)
    return result


def _extract_candidates(page: Any, base_url: str) -> dict[str, list[dict[str, Any]]]:
    payload = page.evaluate(
        """() => {
            const clean = (value) => (value || '').replace(/\\s+/g, ' ').trim();
            const links = Array.from(document.querySelectorAll('a[href]')).slice(0, 80).map((a) => ({
                text: clean(a.innerText || a.getAttribute('aria-label') || a.getAttribute('title')),
                href: a.href || a.getAttribute('href') || ''
            }));
            const forms = Array.from(document.querySelectorAll('form')).slice(0, 20).map((form) => ({
                method: (form.getAttribute('method') || 'GET').toUpperCase(),
                action: form.action || form.getAttribute('action') || '',
                inputs: Array.from(form.querySelectorAll('input, select, textarea')).slice(0, 20).map((input) => ({
                    name: input.getAttribute('name') || '',
                    type: input.getAttribute('type') || input.tagName.toLowerCase()
                }))
            }));
            const buttons = Array.from(document.querySelectorAll('button, [role="button"], input[type="button"], input[type="submit"]')).slice(0, 40).map((button) => ({
                text: clean(button.innerText || button.getAttribute('value') || button.getAttribute('aria-label') || button.getAttribute('title')),
                type: button.getAttribute('type') || button.tagName.toLowerCase()
            }));
            return {links, forms, buttons};
        }"""
    )
    links = [
        {"text": _clip(item.get("text") or "", 100), "href": _sanitize_url(urljoin(base_url, item.get("href") or ""))}
        for item in payload.get("links", [])[:CANDIDATE_LIMIT]
    ]
    forms = [
        {
            "method": _clip(item.get("method") or "GET", 12),
            "action": _sanitize_url(urljoin(base_url, item.get("action") or "")) if item.get("action") else "",
            "inputs": [
                {"name": _clip(inp.get("name") or "", 80), "type": _clip(inp.get("type") or "", 40)}
                for inp in (item.get("inputs") or [])[:20]
            ],
        }
        for item in payload.get("forms", [])[:CANDIDATE_LIMIT]
    ]
    buttons = [
        {"text": _clip(item.get("text") or "", 100), "type": _clip(item.get("type") or "", 40)}
        for item in payload.get("buttons", [])[:CANDIDATE_LIMIT]
    ]
    return {"links": links, "forms": forms, "buttons": buttons}


def _visible_text_sample(page: Any) -> str:
    try:
        text = page.locator("body").inner_text(timeout=1_000)
    except Exception:
        text = ""
    return re.sub(r"\s+", " ", text or "").strip()


def _write_screenshot(
    page: Any,
    artifact_dir: Optional[Path],
    url: str,
    *,
    profile_or_session_used: bool = False,
) -> tuple[Optional[Path], bool, str]:
    reason = _screenshot_save_reason(artifact_dir, profile_or_session_used=profile_or_session_used)
    if reason != "saved":
        return None, False, reason
    if artifact_dir is None:
        return None, False, "disabled_no_save_raw"
    probe_dir = artifact_dir / "browser_probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    path = _collision_safe_path(probe_dir / f"{_safe_slug(url)}.browser_probe.png")
    page.screenshot(path=str(path), full_page=False)
    return path, True, "saved"


def _screenshot_save_reason(
    artifact_dir: Optional[Path],
    *,
    profile_or_session_used: bool,
) -> str:
    if artifact_dir is None:
        return "disabled_no_save_raw"
    if profile_or_session_used:
        return "disabled_profile_or_session_context"
    return "saved"


def _write_raw_html(
    html: str,
    artifact_dir: Optional[Path],
    url: str,
    *,
    save_raw_html: bool = True,
    profile_or_session_used: bool = False,
) -> tuple[Optional[Path], bool, str]:
    reason = _raw_html_save_reason(
        artifact_dir,
        save_raw_html=save_raw_html,
        profile_or_session_used=profile_or_session_used,
    )
    if reason != "saved":
        return None, False, reason
    if artifact_dir is None:
        return None, False, "disabled_no_save_raw"
    probe_dir = artifact_dir / "browser_probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    path = _collision_safe_path(probe_dir / f"{_safe_slug(url)}.browser_probe.html")
    path.write_text(html, encoding="utf-8")
    return path, True, "saved"


def _raw_html_save_reason(
    artifact_dir: Optional[Path],
    *,
    save_raw_html: bool,
    profile_or_session_used: bool,
) -> str:
    if artifact_dir is None:
        return "disabled_no_save_raw"
    if not save_raw_html:
        return "disabled_by_policy"
    if profile_or_session_used:
        return "disabled_profile_or_session_context"
    return "saved"


def _visible_content_likely(
    *,
    text_sample: str,
    candidates: dict[str, list[dict[str, Any]]],
    checkpoint_detected: bool,
    captcha_detected: bool,
    login_required_likely: bool,
    rate_limited: bool,
) -> bool:
    if checkpoint_detected or captcha_detected or rate_limited:
        return False
    if login_required_likely and len(text_sample) < 400:
        return False
    candidate_count = len(candidates.get("links", [])) + len(candidates.get("buttons", []))
    return len(text_sample) >= 160 or candidate_count >= 8


def _url_candidates(links: list[dict[str, str]], target_url: str) -> list[dict[str, str]]:
    if not _is_broad_url(target_url):
        return []
    origin = _origin(target_url)
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    for link in links:
        href = link.get("href") or ""
        if not href.startswith(origin):
            continue
        if not URL_CANDIDATE_RE.search(href + " " + (link.get("text") or "")):
            continue
        if href in seen:
            continue
        seen.add(href)
        candidates.append({"text": _clip(link.get("text") or "", 100), "href": href})
        if len(candidates) >= CANDIDATE_LIMIT:
            break
    return candidates


def _forms_include_password(forms: list[dict[str, Any]]) -> bool:
    for form in forms:
        for item in form.get("inputs", []) or []:
            if (item.get("type") or "").lower() == "password":
                return True
    return False


def _sanitize_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url)
    if not parsed.scheme:
        return url
    query = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        if SENSITIVE_QUERY_RE.search(key):
            query.append((key, "REDACTED"))
        elif value:
            query.append((key, "VALUE"))
        else:
            query.append((key, ""))
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", urlencode(query), ""))


def _is_broad_url(url: str) -> bool:
    parsed = urlparse(url or "")
    path = (parsed.path or "").strip("/")
    return not path or path in {"rank", "ranking", "channels", "channel", "category", "categories"}


def _origin(url: str) -> str:
    parsed = urlparse(url or "")
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""


def _safe_slug(url: str) -> str:
    parsed = urlparse(url or "")
    seed = f"{parsed.netloc}_{parsed.path.strip('/') or 'root'}"
    slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_", seed).strip("._")
    return slug[:120] or "browser_probe"


def _collision_safe_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    for index in range(1, 1000):
        candidate = parent / f"{stem}.{index}{suffix}"
        if not candidate.exists():
            return candidate
    return parent / f"{stem}.{int(time.time() * 1000)}{suffix}"


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "..."
