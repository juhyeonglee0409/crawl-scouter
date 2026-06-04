"""§3.7 합법 경로 — 공식 API·한국 라우팅·약관 금지 문맥 테스트."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from signals_pro import detect_official_paths

passed = failed = 0


def check(label, condition):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        print(f"FAIL  {label}")
        failed += 1


# ── 공식 API 링크 탐지 ──
print("\n=== 공식 API 링크 ===")
html_api = '<a href="/developers">API Docs</a> <a href="https://api-docs.example.com">Reference</a>'
r = detect_official_paths(html_api, "https://example.com/page")
check("개발자 링크 발견", len(r.api_doc_links) >= 1)

html_noapi = '<a href="/about">About</a> <a href="/contact">Contact</a>'
r = detect_official_paths(html_noapi, "https://example.com/page")
check("개발자 링크 없음", len(r.api_doc_links) == 0)


# ── RSS 탐지 ──
print("\n=== RSS 탐지 ===")
html_rss = '<link rel="alternate" type="application/rss+xml" href="/feed.xml">'
r = detect_official_paths(html_rss, "https://example.com/")
check("RSS 발견", r.has_rss)

html_norss = '<link rel="stylesheet" href="/style.css">'
r = detect_official_paths(html_norss, "https://example.com/")
check("RSS 없음", not r.has_rss)


# ── 한국 플랫폼 라우팅 ──
print("\n=== 한국 플랫폼 라우팅 ===")
r = detect_official_paths("", "https://search.naver.com/search.nhn?query=test")
check("네이버 식별", r.korean_platform == "naver")
check("네이버 API 제안", r.korean_api_suggestion is not None)

r = detect_official_paths("", "https://map.kakao.com/place/123")
check("카카오 식별", r.korean_platform == "kakao")

r = detect_official_paths("", "https://www.google.com/search?q=test")
check("비한국 → None", r.korean_platform is None)


# ── 약관 금지 문맥 매칭 ──
print("\n=== 약관 금지 문맥 (AND 조건) ===")

# 키워드 + 금지 동시 → 플래그 ON
html_both = "<p>자동화된 수단을 이용한 데이터 수집을 금지합니다.</p>"
r = detect_official_paths(html_both, "https://example.com/terms")
check("키워드+금지 → 플래그 ON", r.terms_prohibition_flag)
check("매칭 문맥 존재", r.terms_matched_context is not None)

# 키워드만 (한국 표준 약관 템플릿) → 플래그 OFF
html_keyword_only = "<p>본 서비스는 자동화된 수단을 포함한 다양한 방법으로 이용할 수 있습니다.</p>"
r = detect_official_paths(html_keyword_only, "https://example.com/terms")
check("키워드만 단독 → 플래그 OFF", not r.terms_prohibition_flag)

# 금지만 (다른 맥락) → 플래그 OFF
html_prohibit_only = "<p>음란물 게시를 금지합니다.</p>"
r = detect_official_paths(html_prohibit_only, "https://example.com/terms")
check("금지만 단독 → 플래그 OFF", not r.terms_prohibition_flag)

# 영문 약관
html_en = "<p>Automated scraping or crawling is prohibited without prior consent.</p>"
r = detect_official_paths(html_en, "https://example.com/terms")
check("영문 약관 매칭", r.terms_prohibition_flag)

# 빈 HTML
r = detect_official_paths("", "https://example.com/")
check("빈 HTML → 전부 음성", not r.terms_prohibition_flag and len(r.api_doc_links) == 0)


# ── 요약 ──
print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
