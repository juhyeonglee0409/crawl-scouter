# 진척 체크리스트 (기능 기준)

버전 승격 대신 "기능 단위"로 진척을 센다. 미리 당겨 구현한 것도 ✅로 잡혀,
다음 단계 진입 시 "이미 해놓은 것"이 깔끔하게 보인다.
범례: ✅ 완료 / 🟡 부분 / ❌ 미착수 / ⏸ 보류(장기)

---

## §3 진단 항목 (명세 핵심 — 항목 기준 진척)

| # | 항목 (명세 §3) | 상태 | 비고 |
|---|---|---|---|
| 3.0 | 운영정책 (타임아웃·UA·crawl-delay) | ✅ | Fetcher, DEFAULT_UA, delay 준수 |
| 3.1 | robots.txt (RFC 9309 해석) | ✅ | protego, allowed_for_ua, sitemap 지시어 |
| 3.2 | HTTP 응답 (status·type·size·시간) | ✅ | probe_http |
| 3.3 | 차단/보안 식별 | ✅ | 기본 게이트 ✅, 제공자 시그니처(7종) ✅, Unknown Mitigation AND ✅, challenge 시 Phase 2 자동 확장 ✅ |
| 3.4 | 렌더링 (SSR_FULL/PARTIAL/CSR) | ✅ | FULL/PARTIAL ✅, CSR_SUSPECTED ✅ / CSR·challenge 시 Playwright 2단계 ✅ |
| 3.5 | 데이터 위치·숨은 API | ✅ | script JSON·HTML구조·JSON-LD 추출 ✅, API 등급화·GraphQL ✅, HEAD 검증 ✅ |
| 3.6 | 페이지네이션 | ✅ | detect_pagination, totalCount(JSON+텍스트), hasMore |
| 3.7 | 합법 경로 | ✅ | sitemap ✅, 공식 API 링크 ✅, 한국 라우팅 ✅, 약관 금지 문맥 ✅ |
| 3.8 | selector 안정성 | ✅ | 난수 클래스 비율, JSON-LD/data-* 대안 감지 |
| 3.9 | 인코딩 진단 | ✅ | 인코딩 폴백·brotli ✅, 이모지/CJK/BOM 진단 ✅ |

**항목 진척: 완료 10 / 부분 0 / 미착수 0 → 100% 완전완료**

---

## §7 버전 로드맵 (참고 — 어느 버전 기능까지 닿았나)

- **v0.1** ✅ 완료 — robots·HTTP·프레임워크·sitemap·텍스트 리포트
- **v0.2** ✅ 완료 — 데이터배열·schema점수·HTML/script추출·SSR_FULL/PARTIAL·CSR감지·완전성
- **v0.3** ✅ 완료 — 숨은 API 등급화 ✅·GraphQL ✅·규모→시간 ✅·HEAD 검증 ✅
- **v0.4** ✅ — Playwright 2단계
- **v0.5** ✅ — HTML 리포트 ✅ / challenge mock 테스트셋 ✅
- **v0.6** ✅ — Scouter rename ✅ / §13 용어 정리 ✅ / legacy alias 제거 ✅
- **v0.7** ✅ — §11 LLM 해석 레이어 ✅ / mock 통합 ✅ / HTML·JSON 표시 ✅
- **v0.8** ✅ — §12 실행 프로토콜 ✅ / BestPath별 계획 ✅ / agent_prompt ✅

---

## 1차 마일스톤

✅ 완료. URL 1개를 넣어 경량 진단 → 필요 시 Playwright 2단계 → 텍스트/JSON/HTML 리포트까지 생성하고,
challenge·robots·login·PII를 비용/일정 리스크로 표시하는 내부 1차 판단 도구 상태.

---

## 백로그 (문제 주도로 발견된 개선거리)

- ✅ 모듈 분리 — legacy monolith 삭제, 10개 책임 모듈 + scouter.py CLI 전환, import smoke 회귀 추가
- ✅ v0.6 alias 정리 — GateSignal/detect_gate/VERIFICATION_GATE 정본화, legacy alias 제거
- ✅ v0.6b public output 용어 전환 — TXT/HTML/JSON은 verification/access control/GateSignal 계열로 표시
- ✅ winner 중복 선택 — 가치 키 개수 보너스로 정보 많은 후보 우선(oxylabs Next.js 상품 배열 회귀 추가)
- ✅ 순수 JS CSR 감지 (quotes/js) — CSR/CSR_SUSPECTED 시 Playwright 2단계로 렌더 HTML·XHR/fetch·쿠키 관찰
- ✅ challenge → Phase 2 자동 확장 — 통과 시 API/DOM 기반 Best Path, 미통과 시 manual_review
- ✅ HEAD 검증 — A/B급 API 실제 호출 확인 (v0.3 완료, 24 테스트)
- ✅ sitemap HEAD Content-Type 검증 — robots sitemap이 text/html catch-all이면 Best Path에서 제외
- ✅ 콘텐츠 카운팅 div/span — 보이는 텍스트·semantic/div-span 노드·JS shell 비중으로 STATIC/CSR 경계 보정
- ⏸ curl_cffi 차단 통과 (소프트콘·philpapers) — 장기
- ⏸ 약관 자동수집 금지 매칭 (§3.7) — 판단 난이도 최고, 장기

---

## web_fetch 검증된 사이트 풀 (재사용)

| 사이트 | 구조 | 검증 상태 |
|---|---|---|
| books.toscrape.com | HTML 구조(article), 텍스트 totalCount | ✅ SSR_PARTIAL 확인 |
| quotes.toscrape.com | HTML 구조(div) | ✅ SSR_STATIC 확인 |
| scrapethissite.com/pages/forms | 테이블(tr/td), "25 items" | ✅ 테이블 추출 확인 |
| sandbox.oxylabs.io/products | Next.js + 상품, 중복多, "3000 results" | ✅ ① winner 선택 검증 |
---

## v0.6b Verification Gate Phase 2

- DONE: verification_gate triggers Playwright Phase 2 automatically.
- DONE: GateStatus stored as passed / restricted / not_attempted / phase2_error.
- DONE: pass criteria use page.goto status, gate-title signatures, content growth, meaningful-node growth, and same-origin JSON API evidence.
- DONE: Best Path becomes api_direct, playwright, or manual_review from gate Phase 2 outcome.
- DONE: TXT/HTML/JSON public output keeps v0.6b verification/gate terminology.
- TEST: 371 PASS / 0 FAIL.

---

## Scouter Rename

- DONE: legacy entrypoint removed; scouter.py is the CLI entrypoint.
- DONE: ScoutReport is canonical; legacy report alias removed.
- DONE: scout() is canonical; legacy function shim removed.
- DONE: report titles use Crawl Scout Report / Crawl Scout HTML Report.
- DONE: default UA remains CharlesSmith/{VERSION}; current release UA is CharlesSmith/0.8.
- DONE: logger name changed to scouter.
- DONE: sample reports regenerated through scouter.py output.

---

## Legacy Alias Removal

- DONE: Scouter rename aliases removed; old module/report names fail on import.
- DONE: §13 aliases removed; GateSignal/detect_gate/VERIFICATION_GATE are the only supported names.
- DONE: RenderMode.VERIFICATION_GATE value is `verification_gate`.
- DONE: old imports fail for BlockSignal, detect_block, detect_antibot_provider, CHALLENGE_* constants, and PROVIDER_SIGNATURES.
- DONE: GateSignal.is_blocked and GateSignal(is_blocked=...) removed.
- TEST: 377 PASS / 0 FAIL.

---

## v0.7 LLM Interpretation Layer

- DONE: LLMConfig and LLMInterpretation dataclasses added to schemas.
- DONE: llm_layer.py sanitizes structured ScoutReport data; raw HTML is not sent.
- DONE: query parameters and PII-like sample keys are scrubbed before payload construction.
- DONE: mock client, batch/single payloads, refusal fallback, parse-error, timeout, and rate-limit paths are covered.
- DONE: scout() keeps existing positional call compatibility and adds keyword-only llm_config/_llm_client.
- DONE: LLM off keeps existing JSON shape; LLM on adds llm_interpretation.
- DONE: HTML report shows Executive Brief and detailed LLM sections when present.
- TEST: 398 PASS / 0 FAIL.

---

## v0.8 Execution Protocol

- DONE: ProtocolConfig and §12 protocol dataclasses added to schemas.
- DONE: protocol_builder.py creates rule-based ExecutionProtocol without importing llm_layer or report_html.
- DONE: BestPath enum values drive api/html/sitemap/rendered_dom/manual_review protocol branches.
- DONE: pre_check covers robots, gate, login, terms, and risk level.
- DONE: connection_test excludes sensitive headers such as Authorization, Cookie, X-API-Key, and token headers.
- DONE: pagination, retry, storage, and verification plans are emitted for executable paths.
- DONE: manual_review emits notes only, including observed_but_not_verified API URLs when present.
- DONE: agent_prompt_enabled adds the §12.8 coding-agent prompt with protocol JSON and sensitive-header rule.
- DONE: HTML and JSON reports include protocol only when enabled.
- TEST: 418 PASS / 0 FAIL.
- QA: 9 live-site reports regenerated, protocol quality checked, Warning Items 0, QA PASS.

---

## Directory Cleanup

- DONE: specs/memos/handover moved under docs/.
- DONE: QA summaries and review zip packages moved under artifacts/.
- DONE: reports/ kept at project root as the current runnable output folder.
- DONE: Python and pytest caches removed.

---

## External Review Improvements

- DONE: VERSION/UA/CLI/docs aligned to current v0.8 release while keeping the CharlesSmith UA persona.
- DONE: QUICKSTART.md added for external reviewers.
- DONE: Best Path Trace added to ExecutionProtocol, JSON, and HTML details.
- DONE: API candidates classified as data/ad/tracking/auth/docs and non-data APIs are demoted from collection planning.
- DONE: Execution Protocol 5a hints added: sample_record_hint and json_path_hints from existing data.
- DONE: Execution Protocol 5b hints added: selector_hints and wait_condition from existing DOM/API signals.

---

## Release Packaging

- DONE: pyproject.toml added for editable installs and `scouter` console entry point.
- DONE: `scouter --version` prints `CrawlScouter 0.8 (CharlesSmith)`.
- DONE: CLI default errors are one-line user-facing messages; `--verbose` prints traceback.
- DONE: scout() input contract hardened for URL type, URL scheme, UA, and delay validation.
- DONE: mypy configured in `pyproject.toml`; 15 source modules pass `check_untyped_defs` and `disallow_incomplete_defs`.
- DONE: text report output cleaned for professional CLI use; internal spec numbers, scores, raw signatures, and placeholders removed.
- DONE: `SCOUTER_OUTPUT_DIR` and `--out-dir` automatic report saving added; priority is `--out` > `--out-dir` > env > stdout.
- DONE: progress logs and completion copy use the Charles Smith scouting tone (`scouting robots.txt -> scoped...`, `Scout complete. Returning to camp.`).
- DONE: MIT LICENSE and CHANGELOG.md added.
- DONE: .gitignore covers Python caches, build artifacts, env files, egg-info, and generated report HTML/JSON.
