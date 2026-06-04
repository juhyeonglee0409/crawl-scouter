"""HTTP client and response probing."""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING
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


class Fetcher:
    """진단 요청용 HTTP 클라이언트.

    §3.0 정책 적용: 타임아웃·재시도·crawl-delay 준수·UA 명시.
    같은 호스트의 연속 요청 사이에 delay를 보장한다.
    """

    def __init__(self, ua: str = DEFAULT_UA, delay: float = DEFAULT_DELAY):
        httpx = _load_httpx()
        self._httpx = httpx
        self.ua = ua
        self.delay = delay
        self._last_request_at: dict[str, float] = {}
        self._client = httpx.Client(
            timeout=TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": ua, "Accept-Encoding": "gzip, br, zstd"},
        )

    def _respect_delay(self, host: str) -> None:
        last = self._last_request_at.get(host)
        if last is not None:
            elapsed = time.time() - last
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)
        self._last_request_at[host] = time.time()

    def get(self, url: str, *, raise_for_status: bool = False) -> "httpx.Response":
        httpx = self._httpx
        host = urlparse(url).netloc
        self._respect_delay(host)
        last_exc = None
        for attempt in range(RETRIES + 1):
            try:
                resp = self._client.get(url)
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
        host = urlparse(url).netloc
        self._respect_delay(host)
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
