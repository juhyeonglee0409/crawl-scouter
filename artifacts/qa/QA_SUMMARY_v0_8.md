# v0.8 Protocol QA Summary

Generated: 2026-06-04

Scope: 9 live sites. `txt`, `html`, and `json` reports regenerated in `reports/`.

## Run Result

- All 9 sites completed successfully.
- Every regenerated report uses `diagnostic_version=0.8` and `diagnostic_ua=CharlesSmith/0.8`.
- Every HTML report contains `id="execution-protocol"` and `Best Path Trace`.
- Protocol default mode was used. `agent_prompt` is `no` for all rows because `--agent-prompt` was not requested.
- Sensitive headers check passed: no `Authorization`, `Cookie`, `Set-Cookie`, `X-API-Key`, or `X-Auth-Token` appears in protocol connection headers.
- v0.8 review additions are visible in live reports: `best_path_trace`, `selector_hints`, `json_path_hints`, and `wait_condition`.

## Summary Table

| 사이트 | Best Path | protocol.source | connection_test URL | pagination | estimated_time | selector/wait | 특이사항 |
|---|---|---|---|---|---|---|---|
| quotes.toscrape.com | requests | html | https://quotes.toscrape.com/ | unknown | 규모 미상 | `div.quote`; after GET selector count | 정적 HTML. 페이지네이션 총량 신호 없음 |
| books.toscrape.com | requests | html | https://books.toscrape.com/ | page_param / total 1,000 / per 20 / pages 50 | 약 1.7분 | `article.product_pod`; after GET selector count | 총량/per-page 반영 정상 |
| scrapethissite.com/pages/forms | requests | html | https://scrapethissite.com/pages/forms/ | unknown | 규모 미상 | `tr.team`; after GET selector count | 테이블 HTML 수집 경로 |
| sandbox.oxylabs.io/products | requests | html | https://sandbox.oxylabs.io/products | page_param / total 3,000 / per 32 / pages 94 | 약 3.1분 | field hints; after GET selector count | Next.js 데이터. JSON path hint `$.props.pageProps.products[*]` |
| quotes.toscrape.com/js | playwright | rendered_dom | https://quotes.toscrape.com/js/ | unknown | 규모 미상 | `div.quote`; `networkidle` + `wait_for_selector` | Phase 2 DOM 데이터 기반 |
| viewership.softc.one | manual_review | null | null | null | null | null | verification_gate 미통과. manual_review checklist 있음 |
| search.naver.com | playwright | rendered_dom | https://search.naver.com/ | unknown | 규모 미상 | `div.TwoColumnView-module__info___x`; `networkidle` + selector | robots disallowed risk. 공식 Naver Search API 제안 포함 |
| quotes.toscrape.com/login | playwright | rendered_dom | https://quotes.toscrape.com/login | unknown | 규모 미상 | no selector; `networkidle` + visible evidence | login_required=true, 세션 주입 안내 note |
| auro.live | sitemap_first | sitemap | https://auro.live/sitemap.xml | none / sitemap URL list | 규모 미상 | sitemap XML response | 유효 sitemap 우선 |

## Criteria Check

| 기준 | 결과 |
|---|---|
| Best Path와 protocol.source 일치 | PASS |
| connection_test.url 접근 경로 적절성 | PASS |
| pagination 정보와 진단 결과 일치 | PASS |
| estimated_time 현실성 | PASS |
| manual_review connection_test=null + notes 대안 | PASS |
| 민감 header 제외 | PASS |
| Best Path Trace 표시 | PASS |
| selector_hints / wait_condition 표시 | PASS |
| agent_prompt 포함 시 JSON 포함 | N/A (`--agent-prompt` 미사용) |

## Warning Items

None.

## QA Result

QA PASS
