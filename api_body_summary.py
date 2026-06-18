"""Bounded JSON response-body summaries for browser-observed APIs."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

MAX_JSON_BODY_BYTES = 256_000
MAX_FIELD_PATHS = 80
MAX_SAMPLE_SCALARS = 24
MAX_SAMPLE_VALUE_CHARS = 120

SECRET_KEY_RE = re.compile(
    r"(authorization|auth|cookie|session|csrf|xsrf|token|secret|password|passwd|jwt|api[_-]?key|access[_-]?key|signature|sig)",
    re.IGNORECASE,
)

CHZZK_CHANNEL_PROFILE_RE = re.compile(r"^/service/v1/channels/[^/]+/?$")
CHZZK_CHANNEL_CONTEXT_RE = re.compile(r"^/service/v1/channels/[^/]+/(videos|clips|data)(?:/|$)")

CHZZK_PROFILE_PATHS = (
    "content.channelId",
    "content.channelIdHash",
    "content.channelName",
    "content.channelDescription",
    "content.followerCount",
    "content.channelImageUrl",
    "content.openLive",
)

CHZZK_CONTEXT_FIELD_RE = re.compile(r"(?:^|\.)(title|videoTitle|category|categoryName|gameCategory)(?:$|\.)", re.I)


def redact_url_secrets(url: str | None) -> str:
    parsed = urlparse(url or "")
    if not parsed.query:
        return url or ""
    redacted = []
    changed = False
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        if SECRET_KEY_RE.search(key):
            redacted.append((key, "<redacted>"))
            changed = True
        else:
            redacted.append((key, value))
    if not changed:
        return url or ""
    return urlunparse(parsed._replace(query=urlencode(redacted, doseq=True)))


def is_json_content_type(content_type: str | None) -> bool:
    return "json" in (content_type or "").lower()


def is_allowed_json_api_scope(api_url: str | None, target_url: str | None) -> bool:
    api = urlparse(api_url or "")
    target = urlparse(target_url or "")
    api_host = (api.hostname or "").lower()
    target_host = (target.hostname or "").lower()
    if not api_host or not target_host:
        return False
    if api_host == target_host or api_host.endswith("." + target_host) or target_host.endswith("." + api_host):
        return True
    if (
        target_host in {"chzzk.naver.com", "m.chzzk.naver.com"}
        or target_host.endswith(".chzzk.naver.com")
    ) and api_host == "api.chzzk.naver.com":
        return api.path.startswith("/service/v1/channels/")
    return False


def summarize_json_response_body(
    *,
    url: str,
    target_url: str,
    status: int | None,
    resource_type: str,
    content_type: str | None,
    headers: dict[str, Any] | None,
    body: bytes | str | None,
    max_bytes: int = MAX_JSON_BODY_BYTES,
) -> dict[str, Any] | None:
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    safe_url = redact_url_secrets(url)
    if resource_type not in {"xhr", "fetch"}:
        return None
    if status is None or not (200 <= status < 300):
        return None
    if not is_json_content_type(content_type):
        return {
            "captured": False,
            "parse_status": "skipped",
            "reason": "non_json_content_type",
            "byte_length": None,
            "max_bytes": max_bytes,
            "url": safe_url,
        }
    if not is_allowed_json_api_scope(url, target_url):
        return {
            "captured": False,
            "parse_status": "skipped",
            "reason": "outside_allowed_scope",
            "byte_length": None,
            "max_bytes": max_bytes,
            "url": safe_url,
        }
    declared_length = _to_int(headers.get("content-length"))
    if declared_length is not None and declared_length > max_bytes:
        return {
            "captured": False,
            "parse_status": "skipped",
            "reason": "oversize_content_length",
            "byte_length": declared_length,
            "max_bytes": max_bytes,
            "url": safe_url,
        }
    if body is None:
        return {
            "captured": False,
            "parse_status": "skipped",
            "reason": "body_not_available",
            "byte_length": None,
            "max_bytes": max_bytes,
            "url": safe_url,
        }
    body_bytes = body.encode("utf-8") if isinstance(body, str) else body
    byte_length = len(body_bytes)
    if byte_length > max_bytes:
        return {
            "captured": False,
            "parse_status": "skipped",
            "reason": "oversize_body",
            "byte_length": byte_length,
            "max_bytes": max_bytes,
            "url": safe_url,
        }
    try:
        text = body_bytes.decode("utf-8")
        parsed = json.loads(text)
    except Exception as exc:
        return {
            "captured": False,
            "parse_status": "parse_error",
            "reason": f"{type(exc).__name__}: {exc}",
            "byte_length": byte_length,
            "max_bytes": max_bytes,
            "url": safe_url,
        }

    field_paths: list[str] = []
    sample_scalars: dict[str, Any] = {}
    _walk_json(parsed, "", field_paths, sample_scalars)
    profile_paths = [path for path in CHZZK_PROFILE_PATHS if path in field_paths]
    contextual_paths = [path for path in field_paths if CHZZK_CONTEXT_FIELD_RE.search(path)]
    classification = classify_body_summary(url=safe_url, field_paths=field_paths)
    return {
        "captured": True,
        "parse_status": "parsed",
        "reason": "parsed_json_summary",
        "byte_length": byte_length,
        "max_bytes": max_bytes,
        "field_paths": field_paths[:MAX_FIELD_PATHS],
        "profile_field_paths": profile_paths,
        "contextual_field_paths": contextual_paths[:MAX_FIELD_PATHS],
        "sample_scalars": sample_scalars,
        "classification": classification,
        "url": safe_url,
    }


def classify_body_summary(*, url: str, field_paths: list[str]) -> dict[str, Any]:
    path = urlparse(url or "").path
    has_name = "content.channelName" in field_paths
    has_id = "content.channelId" in field_paths or "content.channelIdHash" in field_paths
    if CHZZK_CHANNEL_PROFILE_RE.match(path) and has_name and has_id:
        return {
            "kind": "chzzk_channel_profile",
            "usable_for_profile_intent": True,
            "contextual_only": False,
            "reason": "CHZZK channel identity fields present",
        }
    if CHZZK_CHANNEL_CONTEXT_RE.match(path):
        return {
            "kind": "chzzk_channel_context",
            "usable_for_profile_intent": False,
            "contextual_only": True,
            "reason": "CHZZK VOD/card or channel-home context endpoint",
        }
    return {
        "kind": "json_data",
        "usable_for_profile_intent": False,
        "contextual_only": False,
        "reason": "generic JSON summary",
    }


def body_summary_supports_profile_intent(summary: Any) -> bool:
    if not isinstance(summary, dict):
        return False
    if not summary.get("captured") or summary.get("parse_status") != "parsed":
        return False
    classification = summary.get("classification") or {}
    return bool(classification.get("usable_for_profile_intent"))


def body_summary_contextual_only(summary: Any) -> bool:
    if not isinstance(summary, dict):
        return False
    classification = summary.get("classification") or {}
    return bool(classification.get("contextual_only"))


def _walk_json(value: Any, path: str, field_paths: list[str], sample_scalars: dict[str, Any]) -> None:
    if len(field_paths) >= MAX_FIELD_PATHS and len(sample_scalars) >= MAX_SAMPLE_SCALARS:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_path = f"{path}.{key_text}" if path else key_text
            _walk_json(child, child_path, field_paths, sample_scalars)
        return
    if isinstance(value, list):
        array_path = f"{path}[]" if path else "[]"
        if array_path not in field_paths and len(field_paths) < MAX_FIELD_PATHS:
            field_paths.append(array_path)
        for child in value[:1]:
            _walk_json(child, array_path, field_paths, sample_scalars)
        return
    if path and path not in field_paths and len(field_paths) < MAX_FIELD_PATHS:
        field_paths.append(path)
    if path and len(sample_scalars) < MAX_SAMPLE_SCALARS:
        if SECRET_KEY_RE.search(path):
            sample_scalars[path] = "<redacted>"
        elif isinstance(value, (str, int, float, bool)) or value is None:
            sample_scalars[path] = _truncate_scalar(value)


def _truncate_scalar(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_SAMPLE_VALUE_CHARS:
        return value[: MAX_SAMPLE_VALUE_CHARS - 3] + "..."
    return value


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except ValueError:
        return None
