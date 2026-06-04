"""Network verification for API candidates."""

from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

from fetcher import Fetcher
from schemas import ApiHeadResult

_HEAD_VERIFY_LIMIT = 5


def verify_api_candidates_head(
    fetcher: Fetcher,
    base_url: str,
    candidates: list[Any],
) -> list[ApiHeadResult]:
    """§3.5 HEAD 검증 — A/B급 후보에 HEAD 요청.

    200 + application/json → A급 확정 (confirmed)
    200 + text/html        → 오인 확정 (rejected)
    405 / 401 / 403        → B급 유지 (pending)
    200 + 기타 CT / CT 부재 → B급 유지 (pending)
    요청 실패              → B급 유지 (error)
    """
    targets = [c for c in candidates if c.grade in ("A", "B") and getattr(c, "usable_for_collection", True)][
        :_HEAD_VERIFY_LIMIT
    ]
    results = []

    for cand in targets:
        abs_url = urljoin(base_url, cand.url)
        try:
            resp = fetcher.head(abs_url)
            status = resp.status_code
            ct = (resp.headers.get("content-type") or "").lower().strip()

            if status == 200 and "application/json" in ct:
                results.append(
                    ApiHeadResult(
                        cand.url, cand.grade, "A", status, ct, "confirmed", "HEAD 200 + application/json → A급 확정"
                    )
                )
            elif status == 200 and "text/html" in ct:
                results.append(
                    ApiHeadResult(
                        cand.url, cand.grade, "rejected", status, ct, "rejected", "HEAD 200 + text/html → 오인(제외)"
                    )
                )
            elif status in (405, 401, 403):
                results.append(
                    ApiHeadResult(
                        cand.url, cand.grade, "B", status, ct or None, "pending", f"HEAD {status} → 검증 보류(B급 유지)"
                    )
                )
            else:
                # 200+기타CT / 기타상태코드 → 보류
                results.append(
                    ApiHeadResult(
                        cand.url,
                        cand.grade,
                        "B",
                        status,
                        ct or None,
                        "pending",
                        f"HEAD {status} CT={ct or '없음'} → 검증 보류(B급 유지)",
                    )
                )
        except Exception as e:
            results.append(
                ApiHeadResult(
                    cand.url,
                    cand.grade,
                    "B",
                    None,
                    None,
                    "error",
                    f"HEAD 실패({type(e).__name__}) → 검증 보류(B급 유지)",
                )
            )

    return results
