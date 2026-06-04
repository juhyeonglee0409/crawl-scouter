# Scouter Sample QA Summary

실행 일시: 2026-06-03 22:08-22:13 KST  
도구: `scouter.py` / UA `CharlesSmith/0.5`  
대상: 실사이트 9개  
산출물: `reports/` txt/html/json 27개  
결론: QA PASS

| 사이트 | Best Path | 렌더링 | 데이터 위치 | API 신호 | Verification/Gate | 특이사항 |
|--------|-----------|--------|-------------|----------|-------------------|----------|
| quotes.toscrape.com | requests | SSR_STATIC | `html.div.quote#0`, 10개 | 없음 | none | 정적 HTML 데이터. requests 추천 적절 |
| books.toscrape.com | requests | SSR_PARTIAL | `html.article.product_pod#2`, 20개 | 없음 | none | 총 1,000개 / per page 20. 예상 50요청, 약 2분 |
| scrapethissite.com/pages/forms | requests | SSR_STATIC | `html.tr.team#1`, 25개 | 없음 | none | 테이블형 데이터. requests 추천 적절 |
| sandbox.oxylabs.io/products | requests | SSR_PARTIAL | `next_data.props.pageProps.products#0`, 32개 | 없음 | none | Next.js 내장 데이터. 총 3,000개 / per page 32, 약 94요청 |
| quotes.toscrape.com/js | playwright | Phase 1 csr, Phase 2 SSR_STATIC | Phase 2 `html.div.quote#0`, 10개 | 관찰 API 0 | none | 초기 HTML에는 데이터 없음. 렌더 DOM에서만 데이터 발견 |
| viewership.softc.one | manual_review | verification_gate | 구조화 배열 미발견 | 없음 | Vercel, restricted | Phase 2 실행됨. Playwright에서도 HTTP 429 / Vercel Security Checkpoint 유지 |
| search.naver.com | api_direct | Phase 1 csr, Phase 2 SSR_STATIC | Phase 2 `html.div.FourColumnItemView-module__inf#4`, 12개 | 관찰 API 17개, 공식 Naver Search API 안내 | none | 브라우저 렌더 후 `www.naver.com` 이동. robots 비용 플래그 있음 |
| quotes.toscrape.com/login | playwright | unknown | 구조화 배열 미발견 | 없음 | none | 로그인 비용 플래그 있음. 첫 확인 경로로 Playwright 추천 적절 |
| auro.live | sitemap | SSR_PARTIAL | `html.div.flex_flex-col_w-full#4`, 3개 | 없음 | none | 유효 sitemap 발견. 총 494개 / per page 3, 약 165요청 |

## Warning Items

0건

## Regression Checks

- Scouter rename: 리포트 제목은 `Crawl Scout Report` / `Crawl Scout HTML Report`.
- UA: 모든 새 JSON 리포트가 `CharlesSmith/0.5` 사용.
- `quotes_toscrape_js`: CSR + Phase 2 DOM-only 데이터에서 Best Path가 `playwright`.
- `softc_viewership`: `verification_gate`에서 Phase 2 자동 실행, 미통과 시 `gate_status=restricted`, Best Path `manual_review`.
- `books_toscrape`: 총 1,000개가 Data Map과 Estimated Work에 반영.
- `auro_live`: 새 실사이트 진단 기준 총 494개가 Data Map과 Estimated Work에 반영.
- `search.naver.com`: 한국 플랫폼 라우팅과 공식 Naver Search API 안내가 TXT 리포트에 표시됨.

## Review Notes

- 9개 사이트 모두 txt/html/json 생성 완료.
- 실행 중 fatal error로 중단된 사이트 없음.
- 일반 정적 사이트에 Playwright가 과하게 추천된 사례 없음.
- JS-only 페이지는 Phase 2 결과를 반영해 Playwright로 판정됨.
- verification gate 사이트는 자동 Phase 2 후 미통과로 분기되어 manual review가 표시됨.
- safe 사이트에는 과한 risk flag가 붙지 않았고, login/robots/gate 케이스에는 비용 플래그가 표시됨.
