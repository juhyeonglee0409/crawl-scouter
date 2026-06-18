"""Profile loading helpers.

Profile values are used in memory only. Reports should store names and
presence, never cookie/header secret values.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from schemas import ProfileSummary

SENSITIVE_HEADER_NAMES = {"authorization", "cookie", "set-cookie", "x-api-key"}
VALID_PROFILE_TRANSPORTS = {"httpx", "curl_cffi", "playwright", "chrome_profile"}


@dataclass
class BrowserProfile:
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    user_agent: Optional[str] = None
    transport: Optional[str] = None
    chrome_executable: Optional[str] = None
    user_data_dir: Optional[str] = None
    profile_directory: Optional[str] = None
    summary: ProfileSummary = field(default_factory=ProfileSummary)


def load_profile(path: Optional[str]) -> BrowserProfile:
    if not path:
        return BrowserProfile()
    profile_path = Path(path)
    if not profile_path.exists():
        raise ValueError(f"profile not found: {path}")
    try:
        data = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"profile invalid JSON: {path}") from exc
    if not isinstance(data, dict):
        raise ValueError("profile must be a JSON object")

    headers_raw = data.get("headers")
    cookies_raw = data.get("cookies")
    headers: dict[Any, Any] = headers_raw if isinstance(headers_raw, dict) else {}
    cookies: dict[Any, Any] = cookies_raw if isinstance(cookies_raw, dict) else {}
    user_agent = data.get("user_agent") or data.get("ua")
    transport = data.get("transport")
    if transport is not None and (
        not isinstance(transport, str) or not transport or transport not in VALID_PROFILE_TRANSPORTS
    ):
        raise ValueError("profile transport must be one of: httpx, curl_cffi, playwright, chrome_profile")
    chrome_executable = data.get("chrome_executable")
    user_data_dir = data.get("user_data_dir")
    profile_directory = data.get("profile_directory")
    if transport == "chrome_profile":
        if not isinstance(chrome_executable, str) or not chrome_executable:
            raise ValueError("chrome_profile requires chrome_executable")
        if not Path(chrome_executable).exists():
            raise ValueError("chrome_profile chrome_executable not found")
        if not isinstance(user_data_dir, str) or not user_data_dir:
            raise ValueError("chrome_profile requires user_data_dir")
        if not Path(user_data_dir).exists():
            raise ValueError("chrome_profile user_data_dir not found")
        if profile_directory is not None and not isinstance(profile_directory, str):
            raise ValueError("chrome_profile profile_directory must be a string")

    cookies_file = data.get("cookies_file")
    if isinstance(cookies_file, str) and cookies_file:
        file_path = Path(cookies_file)
        if not file_path.is_absolute():
            file_path = profile_path.parent / file_path
        try:
            loaded = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"profile cookies_file invalid: {cookies_file}") from exc
        if isinstance(loaded, dict):
            loaded_cookies: dict[Any, Any] = loaded
            cookies = {**cookies, **loaded_cookies}

    clean_headers = {str(k): str(v) for k, v in headers.items()}
    clean_cookies = {str(k): str(v) for k, v in cookies.items()}
    if isinstance(user_agent, str) and user_agent:
        clean_headers = dict(clean_headers)
        clean_headers["User-Agent"] = user_agent

    header_names = sorted(str(k) for k in clean_headers.keys())
    cookie_names = sorted(str(k) for k in clean_cookies.keys())
    summary = ProfileSummary(
        provided=True,
        type=str(data.get("type") or "json"),
        status=str(data.get("status") or "accepted"),
        transport=str(transport) if transport else None,
        header_names=_safe_header_names(header_names),
        cookie_names=cookie_names,
        user_agent_provided=bool(user_agent),
        secret_values_logged=False,
    )
    return BrowserProfile(
        headers=clean_headers,
        cookies=clean_cookies,
        user_agent=str(user_agent) if isinstance(user_agent, str) and user_agent else None,
        transport=str(transport) if isinstance(transport, str) and transport else None,
        chrome_executable=str(chrome_executable) if isinstance(chrome_executable, str) and chrome_executable else None,
        user_data_dir=str(user_data_dir) if isinstance(user_data_dir, str) and user_data_dir else None,
        profile_directory=str(profile_directory) if isinstance(profile_directory, str) and profile_directory else None,
        summary=summary,
    )


def _safe_header_names(names: list[str]) -> list[str]:
    out: list[str] = []
    for name in names:
        low = name.lower()
        if low in SENSITIVE_HEADER_NAMES or "token" in low or "secret" in low:
            out.append(f"{name}:redacted")
        else:
            out.append(name)
    return out
