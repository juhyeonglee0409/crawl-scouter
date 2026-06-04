"""머지 검증 — pro 강점(string-aware 추출, signals) + 동기 강점(HTML추출, 완전성) 공존."""

import sys

sys.path.insert(0, "..")
passed = failed = 0


def check(n, c):
    global passed, failed
    if c:
        passed += 1
        print(f"PASS  {n}")
    else:
        failed += 1
        print(f"FAIL  {n}")


# 1) pro 강점: string-aware 추출 (문자열 안 괄호)
from extract_arrays_v0_2 import _extract_json_chunks, _try_parse_json

trap = 'x=[{"name":"a]b","v":1},{"name":"c}d","v":2},{"name":"ok","v":3}]'
ch = _extract_json_chunks(trap)
check("string-aware: 문자열 안 ] 안 깨짐", len(ch) == 1 and len(_try_parse_json(ch[0])) == 3)

# 2) 동기 강점: HTML 구조 추출 (마커 없는 quotes)
from extract_arrays_v0_2 import extract_array_candidates

q = (
    "<html><body>"
    + "".join(
        f'<div class="quote"><span class="text">Q{i}</span><small class="author">A{i}</small></div>' for i in range(6)
    )
    + "</body></html>"
)
check("HTML 구조 추출: quotes 잡음", len(extract_array_candidates(q)) >= 1)

# 3) pro 강점: API 등급화
import signals_pro as sp

apis = sp.grade_api_candidates('<script>fetch("/api/v2/items?page=1")</script>')
check("API 등급화: fetch 호출 A급", any(c.grade == "A" for c in apis))

# 4) pro 강점: 시간환산
est = sp.estimate_collection_time(480, 100, 2.0)
check("시간환산 동작", "요청" in est or "분" in est)

# 5) 둘 다 살아있나: 동기 완전성 + pro 페이지네이션 일치
pg = sp.detect_pagination('<script>{"totalCount":480,"hasMore":true}</script>')
check("pro 페이지네이션: total 480", pg.total_count == 480)

print(f"\n{'=' * 50}\n{passed} PASS / {failed} FAIL")
sys.exit(0 if failed == 0 else 1)
