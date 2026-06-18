"""HTTP client and response probing."""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING, Any, Optional
from urllib.parse import urlparse

from schemas import (
    BACKOFF_SECONDS,
    DEFAULT_DELAY,
    DEFAULT_UA,
    RETRIES,
    TIMEOUT,
    HttpProbe,
)

logger = logging.getLogger("scouter")

if TYPE_CHECKING:
    import httpx


def _load_httpx():
    try:
        import httpx
    except ModuleNotFoundError as exc:
        if exc.name == "httpx":
            raise
        raise
    return httpx


def _load_curl_cffi():
    try:
        from curl_cffi import requests as cffi_requests
    except ModuleNotFoundError as exc:
        if exc.name == "curl_cffi":
            raise
        raise
    return cffi_requests


class Fetcher:
    """진단 요청용 HTTP 클라이언트.

    §3.0 정책 적용: 타임아웃·재시도·crawl-delay 준수·UA 명시.
    같은 호스트의 연속 요청 사이에 delay를 보장한다.
    """

    def __init__(
        self,
        ua: str = DEFAULT_UA,
        delay: float = DEFAULT_DELAY,
        *,
        transport: str = "httpx",
        headers: Optional[dict[str, str]] = None,
        cookies: Optional[dict[str, str]] = None,
        max_requests: Optional[int] = None,
        max_runtime_seconds: Optional[float] = None,
    ):
        httpx = _load_httpx()
        self._httpx = httpx
        self.transport = transport
        self.ua = ua
        self.delay = delay
        self.max_requests = max_requests
        self.max_runtime_seconds = max_runtime_seconds
        self.requests_made = 0
        self._started_at = time.time()
        self._last_request_at: dict[str, float] = {}
        base_headers = {"User-Agent": ua, "Accept-Encoding": "gzip, br, zstd"}
        if headers:
            base_headers.update(headers)
        if transport == "curl_cffi":
            cffi_requests = _load_curl_cffi()
            self._client = cffi_requests.Session(
                impersonate="chrome131",
                headers=base_headers,
                cookies=cookies or None,
            )
        elif transport == "httpx":
            self._client = httpx.Client(
                timeout=TIMEOUT,
                follow_redirects=True,
                headers=base_headers,
                cookies=cookies or None,
            )
        else:
            raise ValueError(f"unsupported transport: {transport}")

    def _check_budget(self, url: str) -> None:
        if self.max_requests is not None and self.requests_made >= self.max_requests:
            raise RuntimeError(f"request budget exceeded before {url}")
        if self.max_runtime_seconds is not None and time.time() - self._started_at > self.max_runtime_seconds:
            raise RuntimeError(f"runtime budget exceeded before {url}")

    def _respect_delay(self, host: str) -> None:
        last = self._last_request_at.get(host)
        if last is not None:
            elapsed = time.time() - last
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)
        self._last_request_at[host] = time.time()

    def _client_get(self, url: str, headers: Optional[dict[str, str]] = None) -> Any:
        if self.transport == "curl_cffi":
            return self._client.get(url, headers=headers, timeout=TIMEOUT, allow_redirects=True)
        return self._client.get(url, headers=headers)

    def get(
        self,
        url: str,
        *,
        raise_for_status: bool = False,
        headers: Optional[dict[str, str]] = None,
    ) -> "httpx.Response":
        httpx = self._httpx
        host = urlparse(url).netloc
        self._respect_delay(host)
        last_exc = None
        for attempt in range(RETRIES + 1):
            self._check_budget(url)
            try:
                self.requests_made += 1
                resp = self._client_get(url, headers)
                # 4xx는 재시도 안 함 (차단 의도) — §3.0
                if 400 <= resp.status_code < 500:
                    return resp
                if 500 <= resp.status_code < 600 and attempt < RETRIES:
                    time.sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
                    continue
                return resp
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                last_exc = e
                if attempt < RETRIES:
                    time.sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)])
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError("Fetcher.get 도달 불가 경로")

    def head(self, url: str) -> "httpx.Response":
        self._check_budget(url)
        host = urlparse(url).netloc
        self._respect_delay(host)
        self.requests_made += 1
        if self.transport == "curl_cffi":
            return self._client.head(url, timeout=TIMEOUT, allow_redirects=True)
        return self._client.head(url)

    def close(self):
        self._client.close()


TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
META_DESC_RE = re.compile(
    r'<meta\s+[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']',
    re.IGNORECASE,
)


def probe_http(fetcher: Fetcher, url: str) -> tuple[HttpProbe, str]:
    """HTTP GET + 응답 메타 추출. 본문도 함께 반환(framework 탐지에 재사용)."""
    start = time.time()
    resp = fetcher.get(url)
    elapsed_ms = int((time.time() - start) * 1000)

    redirect_chain = [str(h.url) for h in resp.history] + [str(resp.url)]
    ctype = resp.headers.get("content-type")

    text = ""
    title = None
    meta_desc = None
    try:
        text = resp.text
        m = TITLE_RE.search(text)
        if m:
            title = m.group(1).strip()[:200]
        m = META_DESC_RE.search(text)
        if m:
            meta_desc = m.group(1).strip()[:300]
    except Exception as e:
        logger.warning("body decode failed: %s", e)

    return (
        HttpProbe(
            final_url=str(resp.url),
            status_code=resp.status_code,
            redirect_chain=redirect_chain,
            content_type=ctype,
            encoding=resp.encoding,
            content_length=len(resp.content),
            response_headers=dict(resp.headers),
            title=title,
            meta_description=meta_desc,
            elapsed_ms=elapsed_ms,
        ),
        text,
    )
