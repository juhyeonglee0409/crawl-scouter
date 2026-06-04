"""§3.5 HEAD 검증 테스트 — 합성 fixture, 실사이트 없음.

DoD 대응:
  · HEAD 200 + application/json → A급 확정
  · HEAD 200 + text/html → 오인 확정(제외)
  · HEAD 405 → 검증 보류(B급 유지)
  · HEAD 401 → 검증 보류(B급 유지)
  · HEAD 403 → 검증 보류(B급 유지)
  · HEAD 200 + CT 부재 → 검증 보류(B급 유지)
  · HEAD 요청 실패(타임아웃 등) → 검증 보류(B급 유지)
  · C/D급 후보 → HEAD 안 함(스킵)
  · 리미트(5개) 초과 → 5개까지만
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataclasses import dataclass

from api_candidates import verify_api_candidates_head

# ── Mock ──


@dataclass
class MockResponse:
    status_code: int
    _headers: dict

    @property
    def headers(self):
        return self._headers


class MockFetcher:
    """HEAD 응답을 URL별로 미리 지정."""

    def __init__(self, responses: dict, *, fail_urls: set = None):
        # responses: {url: (status, content_type_or_None)}
        self._responses = responses
        self._fail_urls = fail_urls or set()
        self.head_calls = []  # 호출 기록

    def head(self, url):
        self.head_calls.append(url)
        if url in self._fail_urls:
            raise TimeoutError("mock timeout")
        if url in self._responses:
            status, ct = self._responses[url]
            headers = {"content-type": ct} if ct else {}
            return MockResponse(status, headers)
        return MockResponse(404, {})


@dataclass
class FakeCandidate:
    """signals_pro.ApiCandidate 대역."""

    url: str
    grade: str
    reason: str = ""


# ── 테스트 ──

passed = 0
failed = 0


def check(label, condition):
    global passed, failed
    if condition:
        print(f"PASS  {label}")
        passed += 1
    else:
        print(f"FAIL  {label}")
        failed += 1


BASE = "https://example.com"


# 1. 200 + application/json → A 확정
print("\n=== HEAD 200 + application/json ===")
f = MockFetcher({f"{BASE}/api/v1/data": (200, "application/json; charset=utf-8")})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/v1/data", "A")])
check("A급 → confirmed", results[0].verification == "confirmed")
check("verified_grade == A", results[0].verified_grade == "A")
check("HEAD 상태 200", results[0].head_status == 200)


# 2. 200 + text/html → 오인(rejected)
print("\n=== HEAD 200 + text/html ===")
f = MockFetcher({f"{BASE}/api-docs/index": (200, "text/html; charset=utf-8")})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api-docs/index", "B")])
check("오인 → rejected", results[0].verification == "rejected")
check("verified_grade == rejected", results[0].verified_grade == "rejected")


# 3. 405 Method Not Allowed → B 유지
print("\n=== HEAD 405 ===")
f = MockFetcher({f"{BASE}/api/v2/search": (405, None)})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/v2/search", "A")])
check("405 → pending", results[0].verification == "pending")
check("B급 유지", results[0].verified_grade == "B")


# 4. 401 Unauthorized → B 유지
print("\n=== HEAD 401 ===")
f = MockFetcher({f"{BASE}/api/private": (401, None)})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/private", "B")])
check("401 → pending", results[0].verification == "pending")
check("B급 유지", results[0].verified_grade == "B")


# 5. 403 Forbidden → B 유지
print("\n=== HEAD 403 ===")
f = MockFetcher({f"{BASE}/api/locked": (403, "text/plain")})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/locked", "A")])
check("403 → pending", results[0].verification == "pending")
check("B급 유지", results[0].verified_grade == "B")


# 6. 200 + Content-Type 부재 → B 유지
print("\n=== HEAD 200 + CT 부재 ===")
f = MockFetcher({f"{BASE}/api/noct": (200, None)})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/noct", "B")])
check("CT 부재 → pending", results[0].verification == "pending")
check("B급 유지", results[0].verified_grade == "B")


# 7. 요청 실패 (타임아웃) → B 유지
print("\n=== HEAD 실패 (타임아웃) ===")
f = MockFetcher({}, fail_urls={f"{BASE}/api/timeout"})
results = verify_api_candidates_head(f, BASE, [FakeCandidate("/api/timeout", "A")])
check("에러 → error", results[0].verification == "error")
check("B급 유지", results[0].verified_grade == "B")
check("head_status None", results[0].head_status is None)


# 8. C/D급 → 스킵
print("\n=== C/D급 스킵 ===")
f = MockFetcher({})
cands = [FakeCandidate("/api/c", "C"), FakeCandidate("/api/d", "D")]
results = verify_api_candidates_head(f, BASE, cands)
check("C/D급 → 결과 0건", len(results) == 0)
check("HEAD 호출 0회", len(f.head_calls) == 0)


# 9. 리미트 (5개) 초과
print("\n=== 리미트 5개 ===")
f = MockFetcher({f"{BASE}/api/{i}": (200, "application/json") for i in range(10)})
cands = [FakeCandidate(f"/api/{i}", "A") for i in range(10)]
results = verify_api_candidates_head(f, BASE, cands)
check("결과 5건 이하", len(results) <= 5)
check("HEAD 호출 5회 이하", len(f.head_calls) <= 5)


# 10. 혼합 — 여러 후보 한 번에
print("\n=== 혼합 (A확정 + 오인 + 보류) ===")
f = MockFetcher(
    {
        f"{BASE}/api/good": (200, "application/json"),
        f"{BASE}/api/html": (200, "text/html"),
        f"{BASE}/api/maybe": (405, None),
    }
)
cands = [
    FakeCandidate("/api/good", "A"),
    FakeCandidate("/api/html", "B"),
    FakeCandidate("/api/maybe", "B"),
    FakeCandidate("/api/noise", "D"),  # 스킵
]
results = verify_api_candidates_head(f, BASE, cands)
by_url = {r.url: r for r in results}
check("3건 (D 제외)", len(results) == 3)
check("/api/good → confirmed", by_url["/api/good"].verification == "confirmed")
check("/api/html → rejected", by_url["/api/html"].verification == "rejected")
check("/api/maybe → pending", by_url["/api/maybe"].verification == "pending")


# ── 요약 ──
print(f"\n{'=' * 50}")
print(f"{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
