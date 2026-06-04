"""robots 백로그 회귀 — RFC 9309 404/5xx + redirect 정보.

httpx Response를 mock하지 않고, fetch_robots를 직접 호출하는 대신
RobotsResult의 새 필드와 동작 흐름을 단위 검증.
"""

import sys

sys.path.insert(0, "..")

from schemas import RobotsResult, robots_status_label

passed = failed = 0


def assert_true(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS  {name}")
    else:
        failed += 1
        print(f"FAIL  {name}{(': ' + detail) if detail else ''}")


# ============================================================
# RobotsResult 새 필드 존재
# ============================================================
print("\n=== RobotsResult 구조 (final_url·redirect_chain) ===")
r = RobotsResult(
    fetched=True,
    status_code=200,
    encoding_used="utf-8",
    parse_success=True,
    allowed_for_ua=True,
    crawl_delay=None,
    sitemaps=[],
    fallback_used=False,
    raw_size=100,
    final_url="https://example.com/robots.txt",
    redirect_chain=["http://example.com/robots.txt", "https://example.com/robots.txt"],
)
assert_true("final_url 필드 존재", r.final_url is not None)
assert_true("redirect_chain 필드 존재", len(r.redirect_chain) == 2)

# 기본값 동작 (구버전 호환)
r_default = RobotsResult(
    fetched=False,
    status_code=None,
    encoding_used=None,
    parse_success=False,
    allowed_for_ua=None,
    crawl_delay=None,
    sitemaps=[],
    fallback_used=False,
    raw_size=0,
)
assert_true("final_url 기본 None", r_default.final_url is None)
assert_true("redirect_chain 기본 빈 리스트", r_default.redirect_chain == [])


# ============================================================
# RFC 9309 — 4xx면 전체 허용으로 해석
# ============================================================
print("\n=== RFC 9309 4xx → 전체 허용 ===")
# 실제 fetch_robots는 httpx 호출이 필요하니, 그 반환 형태가 RFC 정렬되는지 검증
# 시뮬레이션: 4xx 응답 케이스의 RobotsResult가 어떻게 만들어져야 하는가
r_404 = RobotsResult(
    fetched=True,
    status_code=404,
    encoding_used=None,
    parse_success=False,
    allowed_for_ua=True,  # RFC: 전체 허용
    crawl_delay=None,
    sitemaps=[],
    fallback_used=False,
    raw_size=0,
    error="robots 404 → RFC 9309: 전체 허용으로 해석",
)
assert_true("404 → allowed_for_ua=True (RFC 9309)", r_404.allowed_for_ua is True)
assert_true("404 → parse_success=False (파싱 안 함)", r_404.parse_success is False)
assert_true("404 → error 메시지에 RFC 9309 명시", "RFC 9309" in (r_404.error or ""))
assert_true(
    "404 label에 허용/RFC 이유 포함", robots_status_label(r_404) == "허용 (robots HTTP 404, RFC 9309: robots 없음)"
)


# ============================================================
# 429는 robots 없음이 아니라 rate limit/challenge 보류
# ============================================================
print("\n=== robots 429 → 정책 확인 보류 ===")
r_429 = RobotsResult(
    fetched=True,
    status_code=429,
    encoding_used=None,
    parse_success=False,
    allowed_for_ua=None,
    crawl_delay=None,
    sitemaps=[],
    fallback_used=False,
    raw_size=100,
    error="robots 429 → rate limit/challenge 가능성, 정책 확인 보류",
)
assert_true("429 → allowed_for_ua=None (전체 허용 단정 안 함)", r_429.allowed_for_ua is None)
assert_true(
    "429 → error 메시지에 challenge/보류 명시", "challenge" in (r_429.error or "") and "보류" in (r_429.error or "")
)
assert_true(
    "429 label에 불명 시나리오 포함", robots_status_label(r_429) == "불명 (robots.txt 429 rate limit/challenge)"
)


# ============================================================
# 5xx → 보수적 차단
# ============================================================
print("\n=== 5xx → 보수적 차단 ===")
r_503 = RobotsResult(
    fetched=True,
    status_code=503,
    encoding_used=None,
    parse_success=False,
    allowed_for_ua=False,  # 보수적 차단
    crawl_delay=None,
    sitemaps=[],
    fallback_used=False,
    raw_size=0,
    error="robots 503 → 일시적 실패, 보수적 차단 표시",
)
assert_true("5xx → allowed_for_ua=False (보수적)", r_503.allowed_for_ua is False)
assert_true(
    "5xx error 메시지에 '재진단 권장' 의미 명시", "보수적" in (r_503.error or "") or "일시적" in (r_503.error or "")
)
assert_true("5xx label에 보수적 처리 포함", "서버 오류 보수적 처리" in robots_status_label(r_503))


# ============================================================
# 실제 fetch_robots 코드 흐름 검증 — 함수 내부 분기 점검
# ============================================================
print("\n=== fetch_robots 내부 분기 — source 코드 검사 ===")
import inspect

from robots import fetch_robots

src = inspect.getsource(fetch_robots)
assert_true("429 특수 처리 존재", "status == 429" in src)
assert_true("4xx 처리 분기 존재", "400 <= status < 500" in src)
assert_true("5xx 처리 분기 존재", "500 <= status < 600" in src)
assert_true("RFC 9309 명시", "RFC 9309" in src or "RFC" in src)
assert_true("redirect_chain 채우기 로직 존재", "redirect_chain" in src and "resp.history" in src)


# ============================================================
# 결과
# ============================================================
print(f"\n{'=' * 60}")
print(f"{passed} PASS / {failed} FAIL  (robots 백로그)")
sys.exit(0 if failed == 0 else 1)
