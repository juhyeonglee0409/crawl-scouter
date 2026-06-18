"""robots.txt and sitemap candidate handling."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urljoin, urlparse

from fetcher import Fetcher
from schemas import RobotsResult, SitemapCandidate

ROBOTS_ENCODING_FALLBACKS = ["utf-8", "windows-1252", "iso-8859-1", "euc-kr", "cp949"]


def _load_protego():
    try:
        from protego import Protego
    except ModuleNotFoundError as exc:
        if exc.name == "protego":
            raise
        raise
    return Protego


def fetch_robots(fetcher: Fetcher, host_url: str, ua: str, target_path: str) -> RobotsResult:
    """robots.txt 가져와서 Protego 파싱 + 인코딩 폴백.

    v4 §3.1 — 12%의 사이트가 비UTF-8 robots를 쓴다.

    RFC 9309 §2.3.1.3 (Google 등 주요 크롤러도 따름):
      - 4xx (특히 404): robots 없음 → "전체 허용"으로 해석
      - 5xx: 일시적 실패 → 보수적으로 "전체 거부" (이번 진단 한정)
      - 2xx: 파싱 시도
      - 3xx: redirect 따라감 (httpx follow_redirects=True가 처리)
    """
    robots_url = urljoin(host_url, "/robots.txt")
    try:
        resp = fetcher.get(robots_url)
    except Exception as e:
        return RobotsResult(False, None, None, False, None, None, [], False, 0, error=str(e))

    # redirect 정보 채우기
    final_url = str(resp.url) if resp.url else robots_url
    redirect_chain = [str(h.url) for h in resp.history] + [final_url] if resp.history else [final_url]

    status = resp.status_code

    # 429는 형식상 4xx지만 실제 현장에서는 rate limit/challenge인 경우가 많다.
    # "robots 없음"이라고 말하면 너무 낙관적이므로 정책 확인 보류로 둔다.
    if status == 429:
        return RobotsResult(
            fetched=True,
            status_code=status,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=len(resp.content),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error="robots 429 → rate limit/challenge 가능성, 정책 확인 보류",
        )

    # RFC 9309 — 일반 4xx는 robots 없음으로 해석 → "전체 허용"
    if 400 <= status < 500:
        return RobotsResult(
            fetched=True,
            status_code=status,
            encoding_used=None,
            parse_success=False,  # 파싱 안 함
            allowed_for_ua=True,  # RFC: 전체 허용
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=len(resp.content),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error=f"robots {status} → RFC 9309: 전체 허용으로 해석",
        )

    # 5xx — 일시적 실패. 진단 한정 보수적으로 "전체 거부" 신호.
    # (정상 크롤러는 재시도하지만, 진단은 1회로 끝나므로 보수적 표시)
    if 500 <= status < 600:
        return RobotsResult(
            fetched=True,
            status_code=status,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=False,  # 진단 한정: 5xx는 모르니 차단
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=len(resp.content),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error=f"robots {status} → 일시적 실패, 보수적 차단 표시",
        )

    # 그 외 비-200 (3xx는 follow_redirects가 처리했으니 여기 안 옴, 1xx 등 특이)
    if status != 200:
        return RobotsResult(
            fetched=True,
            status_code=status,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=False,
            raw_size=len(resp.content),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error=f"unexpected status {status}",
        )

    # 200 — 인코딩 폴백으로 파싱
    raw = resp.content
    text = None
    used_encoding = None
    fallback = False
    for i, enc in enumerate(ROBOTS_ENCODING_FALLBACKS):
        try:
            text = raw.decode(enc)
            used_encoding = enc
            fallback = i > 0
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used=None,
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=True,
            raw_size=len(raw),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error="all encodings failed",
        )

    try:
        Protego = _load_protego()
        rp = Protego.parse(text)
        allowed = rp.can_fetch(target_path, ua)
        delay = rp.crawl_delay(ua)
        sitemaps = list(rp.sitemaps) if hasattr(rp, "sitemaps") else []
        if not sitemaps:
            sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
        return RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used=used_encoding,
            parse_success=True,
            allowed_for_ua=allowed,
            crawl_delay=float(delay) if delay else None,
            sitemaps=sitemaps,
            fallback_used=fallback,
            raw_size=len(raw),
            final_url=final_url,
            redirect_chain=redirect_chain,
        )
    except Exception as e:
        return RobotsResult(
            fetched=True,
            status_code=200,
            encoding_used=used_encoding,
            parse_success=False,
            allowed_for_ua=None,
            crawl_delay=None,
            sitemaps=[],
            fallback_used=fallback,
            raw_size=len(raw),
            final_url=final_url,
            redirect_chain=redirect_chain,
            error=f"Protego parse error: {e}",
        )


COMMON_SITEMAP_PATHS = [
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/sitemap-index.xml",
    "/sitemap1.xml",
    "/sitemap.xml.gz",
    "/sitemap_index.xml.gz",
    "/sitemap/sitemap.xml",
    "/sitemaps/sitemap.xml",
    "/wp-sitemap.xml",
    "/sitemap.aspx",
    "/sitemap.php",
    "/rss.xml",
    "/feed.xml",
    "/atom.xml",
    "/.well-known/sitemap",
]

_SITEMAP_XML_CT_HINTS = ("xml", "rss", "atom")
_SITEMAP_GZIP_CT_HINTS = ("gzip", "x-gzip")
_SITEMAP_OPAQUE_CT_HINTS = ("text/plain", "application/octet-stream", "binary/octet-stream")
_SITEMAP_PATH_HINTS = ("sitemap", "feed", "rss", "atom")


def classify_sitemap_head_response(
    url: str, source: str, status: Optional[int], content_type: Optional[str]
) -> tuple[bool, str]:
    """HEAD 결과만으로 sitemap 후보를 보수적으로 분류.

    robots.txt 지시어는 강한 신호지만, HEAD 200 + text/html은 SPA catch-all일 수
    있으므로 유효 후보에서 제외한다.
    """
    if status is None:
        return False, "HEAD 실패"
    if status == 405 and source == "robots":
        return False, "HEAD 405 → robots 지시어 기반 GET 확인 필요"
    if status != 200:
        return False, f"HTTP {status}"

    ct = (content_type or "").lower().strip()
    path = urlparse(url).path.lower()
    has_path_hint = any(hint in path for hint in _SITEMAP_PATH_HINTS)
    has_xml_extension = path.endswith((".xml", ".xml.gz", ".gz"))

    if "html" in ct:
        return False, f"Content-Type {ct or '없음'} → HTML catch-all 가능성"
    if any(hint in ct for hint in _SITEMAP_XML_CT_HINTS):
        return True, f"Content-Type {ct}"
    if any(hint in ct for hint in _SITEMAP_GZIP_CT_HINTS) or path.endswith(".gz"):
        return True, f"gzip sitemap 후보 ({ct or 'Content-Type 없음'})"
    if ct and any(hint in ct for hint in _SITEMAP_OPAQUE_CT_HINTS) and has_path_hint:
        return True, f"{ct} + sitemap 경로 힌트"
    if not ct and source == "robots" and (has_path_hint or has_xml_extension):
        return True, "robots 지시어 + sitemap 경로 힌트 (Content-Type 없음)"
    if not ct:
        return False, "Content-Type 없음"
    return False, f"Content-Type {ct} → sitemap 형식 아님"


def probe_sitemap_candidates(fetcher: Fetcher, host_url: str, robots_sitemaps: list[str]) -> list[SitemapCandidate]:
    """sitemap 후보들에 HEAD 보내 빠르게 존재 확인. v0.1은 존재 여부만.

    재귀 인덱스 파싱·URL 개수 집계는 v0.2+에서.
    """
    candidates: list[tuple[str, str]] = []
    for sm in robots_sitemaps:
        candidates.append((sm, "robots"))
    parsed_host = urlparse(host_url)
    base = f"{parsed_host.scheme}://{parsed_host.netloc}"
    for path in COMMON_SITEMAP_PATHS:
        url = base + path
        if not any(url == c[0] for c in candidates):
            candidates.append((url, "common_path"))

    results = []
    seen = set()
    for url, source in candidates:
        if url in seen:
            continue
        seen.add(url)
        try:
            resp = fetcher.head(url)
            status = resp.status_code
            ctype = resp.headers.get("content-type", "")
            likely, reason = classify_sitemap_head_response(url, source, status, ctype)
        except RuntimeError as exc:
            if "budget exceeded" in str(exc):
                status, ctype, likely, reason = None, None, False, str(exc)
                if source == "robots":
                    results.append(SitemapCandidate(url, source, status, ctype, likely, reason))
                break
            status, ctype, likely, reason = None, None, False, "HEAD failed"
        except Exception:
            status, ctype, likely, reason = None, None, False, "HEAD 실패"
        if status == 200 or source == "robots":
            results.append(SitemapCandidate(url, source, status, ctype, likely, reason))
        # 너무 많은 HEAD 요청은 자제 — 8개까지만
        if len(results) >= 8:
            break
    return results
