# CrawlScouter / Charles v0.10.1 - Pipeline Contract Specification

작성일: 2026-06-13  
패키지: `scouter-charles`  
Runtime version: `0.10.1`  
Default UA: `CharlesSmith/0.10.1`  
Status: current implementation spec  

이 문서는 Charles(CrawlScouter) v0.10.1의 정본 스펙이다. Charles는 사이트를 진단하고 Arthur가 실행할 수 있는 ExecutionProtocol을 생성한다. Charles는 "수집 실행기"가 아니라 "진단기/처방 작성기"다.

v0.10.1은 v0.10.0의 patch release이며, profile-intent public JSON endpoint를 식별하기 위한 bounded API body summary와 CHZZK channel API promotion 규칙을 추가한 버전이다.

## 1. Charles의 정체

Charles는 target URL을 대상으로 다음을 진단한다.

- robots 상태
- HTTP status, redirect, content-type, title, meta
- rendering mode
- data location candidates
- sitemap candidates
- API candidates
- RSC payload candidates
- access gate/checkpoint/login/CAPTCHA/rate-limit signals
- browser/profile phase2 결과
- API response body summary
- Arthur ExecutionProtocol 후보

Charles는 가능성을 진단하고 protocol을 작성하지만, 최종 case judgment를 내리지 않는다. Charles가 `best_path`를 추천하더라도 후속 intent-alignment gate와 operator review가 필요하다.

## 2. Charles가 하지 않는 것

Charles는 다음을 하지 않는다.

- Arthur collect를 실행하지 않는다.
- CollectDirective를 승인하지 않는다.
- CaseResult, DisclosureLog, PublicDemoRow, package canonical data를 수정하지 않는다.
- source absence 의미를 최종 판정하지 않는다.
- login/CAPTCHA/checkpoint를 우회하지 않는다.
- raw token/cookie/auth value를 저장하지 않는다.
- raw API body를 durable artifact로 저장하지 않는다.
- videos/clips/contextual endpoint를 profile identity source로 승격하지 않는다.
- LLM 해석을 법적/최종 판단으로 취급하지 않는다.

Charles의 출력은 ScoutReport와 optional ExecutionProtocol이다. Arthur 실행 여부는 별도 gate다.

## 3. Version And Release Boundary

Version source:

- `schemas.VERSION = "0.10.1"`
- `pyproject.toml` project version = `0.10.1`
- `DEFAULT_UA = f"CharlesSmith/{VERSION}"`
- CLI `--version` -> `CrawlScouter 0.10.1 (CharlesSmith)`

v0.10.1 patch scope:

- package/runtime version과 default UA를 `0.10.1`로 올렸다.
- allowed JSON XHR/fetch response body를 메모리에서 bounded parse한다.
- raw JSON body를 저장하지 않는다.
- body summary에는 field paths, profile/contextual paths, sample scalar, classification만 저장한다.
- CHZZK `service/v1/channels/{hash}` endpoint를 profile-intent usable candidate로 분류한다.
- CHZZK videos/clips/data 등 contextual endpoint는 profile-primary source로 승격하지 않는다.
- token/cookie/auth-like query/scalar 값을 redaction한다.
- oversize, non-JSON, parse-failed body는 promotion하지 않는다.

## 4. Outputs

Charles의 주요 output은 두 가지다.

1. `ScoutReport`
2. `ExecutionProtocol` inside ScoutReport, or extracted protocol JSON

ScoutReport는 전체 진단 로그다. Protocol은 Arthur가 읽는 실행 처방이다.

운영 원칙:

- ScoutReport는 보존한다.
- Arthur에는 top-level protocol만 전달하는 것이 기본이다.
- missing protocol 또는 manual_review/restricted protocol은 Arthur collect로 넘기지 않는다.

## 5. ScoutReport Contract

ScoutReport 주요 fields:

```json
{
  "url": "...",
  "timestamp": "...",
  "diagnostic_version": "0.10.1",
  "diagnostic_ua": "CharlesSmith/0.10.1",
  "delay_used": 1.0,
  "robots": {},
  "http": {},
  "frameworks": [],
  "rendering_judgment": {},
  "sitemap_candidates": [],
  "extra_signals": {},
  "llm_interpretation": null,
  "protocol": {}
}
```

ScoutReport는 "진단의 전체 문맥"이다. Protocol이 partial이거나 missing이어도 ScoutReport 자체는 boundary evidence로 의미가 있다.

## 6. ExecutionProtocol Contract

ExecutionProtocol 주요 fields:

```json
{
  "version": "1.0",
  "generated_at": "...",
  "target_url": "...",
  "best_path": "api_direct | requests | rsc_payload | sitemap_first | playwright | manual_review",
  "best_path_trace": [],
  "pre_check": {},
  "connection_test": {},
  "collection_plan": {},
  "storage": {},
  "verification": {},
  "agent_prompt": null,
  "notes": [],
  "transport": "httpx",
  "profile_required": false,
  "profile_summary": {},
  "rsc_payload_candidates": [],
  "diagnostic_findings": {},
  "recovery_plan": [],
  "url_resolution_needed": false,
  "profile_or_session_likely_needed": false,
  "arthur_inspect_recommended": true,
  "browser_probe": {}
}
```

### 6.1 pre_check

ProtocolPreCheck fields:

- `robots_status`
- `robots_detail`
- `gate_status`
- `gate_detail`
- `login_required`
- `terms_flag`
- `terms_detail`
- `risk_level`

`risk_level=restricted` 또는 `gate_status=restricted`는 Arthur collect로 바로 넘기면 안 된다. boundary로 보존한다.

### 6.2 connection_test

ProtocolConnectionTest fields:

- `method`
- `url`
- `headers`
- `expected_status`
- `expected_content_type`
- `sample_response_hint`

connection_test는 Arthur가 실제 collect 전 request target을 이해하도록 돕는다. 하지만 Charles의 observation이 곧 collect approval은 아니다.

### 6.3 collection_plan

ProtocolCollectionPlan fields:

- `source`
- `fields`
- `pagination`
- `delay_seconds`
- `retry`
- `estimated_items`
- `estimated_time`
- `sample_record_hint`
- `json_path_hints`
- `selector_hints`
- `wait_condition`

source examples:

- `api`
- `html`
- `sitemap`
- `rendered_dom`
- `next_rsc_payload`

If `best_path=manual_review`, `collection_plan` can be null. That is not a collect-ready protocol.

### 6.4 storage

ProtocolStorage fields:

- `format`
- `columns`
- `filename_pattern`
- `encoding`

Charles does not perform Pearson storage. It only emits storage hints.

### 6.5 verification

ProtocolVerification fields:

- `expected_row_count`
- `null_ratio_threshold`
- `dedup_key`
- `sample_check_count`

If `expected_row_count=null`, Arthur must preserve `not_verifiable` even when field coverage looks clean.

## 7. Best Path Decision

Allowed best_path:

- `api_direct`
- `requests`
- `rsc_payload`
- `sitemap_first`
- `playwright`
- `manual_review`

Decision priorities are conservative.

General rules:

- Confirmed reusable API beats brittle DOM selectors.
- RSC payload can be selected when Next.js payload candidates are found and usable.
- rendered DOM can be selected when no reusable API/RSC source is confirmed but rendered content has usable repeated nodes.
- sitemap_first is selected for inventory-like URL discovery.
- manual_review is selected when access boundary, insufficient URL resolution, missing collection plan, or restricted gate prevents safe execution.

Important:

- Charles may recommend Arthur inspect.
- Charles must not imply Arthur collect approval.
- `arthur_inspect_recommended=false` for restricted/manual review cases.

## 8. Robots And HTTP Phase 1

Phase 1 uses conservative unauthenticated/default transport unless configured otherwise.

Phase 1 records:

- robots fetched/status/parse result
- allowed_for_ua
- crawl_delay
- sitemaps
- redirects/final URL
- HTTP status
- content-type
- content length
- title/meta description
- elapsed_ms
- framework markers
- gate/access-control signals

HTTP 403/429/checkpoint/manual review signals do not equal source absence. They are boundary signals.

## 9. Engage Phase 2

Engage Phase 2 is profile/transport-aware diagnostic follow-up.

Possible transports:

- `curl_cffi`
- `playwright`

Inputs:

- operator-approved profile JSON
- optional headers/cookies/user-agent
- transport choice
- max requests/runtime
- save-raw flag

Profile values are used in memory. Reports/protocols store only summary:

- profile provided
- type
- status
- transport
- header names
- cookie names
- user-agent provided
- `secret_values_logged=false`

Secret values are not stored.

Phase 2 records:

- attempted
- trigger
- ok
- checkpoint_cleared
- status_code
- rendered_url
- rendered_html_length
- rendered_title
- rendered_content_type
- gate_status
- rendered frameworks
- rendered judgment
- RSC push count
- RSC payload candidates
- raw artifact saved/not saved reason

Profile Phase 2 success can change a route from restricted/checkpoint to profile-cleared, but it still does not approve collect.

## 10. Browser Probe

Browser probe is a bounded Playwright diagnostic used when manual_review or restricted protocol requires visibility/access-boundary clarification.

It records:

- rendered URL
- status code
- title
- rendered HTML length
- visible text sample
- candidate links/forms/buttons
- observed XHR/fetch APIs
- cookies metadata
- checkpoint/CAPTCHA/login/rate-limit signals
- visible content likelihood

It does not bypass login, CAPTCHA, security checkpoints, or rate limits.

Browser probe artifacts:

- raw artifacts require explicit `--save-raw`
- in profile/session context raw HTML and screenshots are suppressed unless policy later changes
- query values are redacted

## 11. API Candidate Handling

Charles collects API candidates from several surfaces:

- static HTML/script hints
- framework hints
- observed browser XHR/fetch APIs
- HEAD/content-type validation
- body summary classification

API candidate output should include:

- URL with secret query values redacted
- method
- resource type
- status
- content-type
- grade/reason
- verification status if known
- body_summary if safely captured

API candidate promotion is conservative.

Usable API conditions:

- confirmed or strongly indicated JSON data endpoint
- content-type and status support reuse
- endpoint shape can produce collection fields
- body_summary supports profile intent when target intent is profile/current metrics

Demotion examples:

- tracking-only endpoint
- auth/session endpoint
- non-JSON endpoint
- contextual-only endpoint for profile intent
- oversize or parse-failed body
- body_summary missing for API whose body shape is required to confirm profile fields

## 12. API Body Summary v0.10.1

API body summary is the key v0.10.1 addition.

Purpose:

- allow Charles to identify profile JSON fields without storing raw JSON bodies
- prevent DOM card selectors from winning when a safer profile API is present
- preserve only bounded structural information

Captured summary fields include:

- parse status
- field paths
- profile field paths
- contextual field paths
- sample scalar summary
- classification

Storage rule:

- raw JSON body is never stored as durable artifact by this feature.
- only bounded summary is stored.

Redaction rule:

- token/cookie/auth-like query values are redacted.
- token/cookie/auth-like scalar values are redacted.

Failure rule:

- oversize body -> no promotion
- non-JSON body -> no promotion
- parse failure -> no promotion

## 13. CHZZK Profile Classification

CHZZK-specific body summary rule exists because public profile pages expose useful channel profile fields through `api.chzzk.naver.com`.

Profile-usable endpoint pattern:

```text
https://api.chzzk.naver.com/service/v1/channels/{channel_hash}
```

Required signal:

- `content.channelName`
- `content.channelId` or channel hash equivalent

Profile fields:

- `content.channelId`
- `content.channelName`
- `content.channelDescription`
- `content.followerCount`
- `content.channelImageUrl`
- `content.openLive`

Classification:

```json
{
  "kind": "chzzk_channel_profile",
  "usable_for_profile_intent": true,
  "contextual_only": false
}
```

Contextual-only endpoint examples:

- videos
- clips
- data endpoints whose body fields are VOD/card/category/recent content oriented

Classification:

```json
{
  "kind": "chzzk_channel_context",
  "usable_for_profile_intent": false,
  "contextual_only": true
}
```

Operational rule:

- CHZZK channel profile API can be primary source for subject identity/current public profile intent.
- VOD/card DOM or videos/clips API can only be contextual unless target intent is explicitly lowered to contextual signal.

## 14. RSC Payload Handling

Charles detects Next.js RSC payloads such as `self.__next_f.push(...)`.

It records:

- push count
- candidate index
- row count
- keys
- types
- classification
- source

If usable RSC payload candidates exist, protocol may select `best_path=rsc_payload`.

RSC detection alone is not enough for final case evidence. Arthur inspect/collect and intent-alignment review still apply.

## 15. Sitemap Handling

Charles checks:

- robots-discovered sitemaps
- common sitemap paths
- HEAD/content-type validation
- likely validity

Sitemap candidate fields:

- `url`
- `discovered_from`
- `head_status`
- `head_content_type`
- `likely_valid`
- `validation_reason`

Sitemap can support inventory work, but profile/current metric extraction usually needs API/DOM/RSC source.

## 16. Gate And Access Boundary Semantics

GateStatus values:

- `none`
- `passed`
- `restricted`
- `not_attempted`
- `phase2_error`

Boundary signals include:

- HTTP 403
- HTTP 429
- security checkpoint
- CAPTCHA
- login required
- session/profile likely needed
- manual review
- restricted gate
- robots disallow
- terms flag
- missing collection plan

Boundary is not source absence.

Charles should preserve boundary details and avoid forcing a collect-ready protocol.

## 17. LLM Layer

Charles has optional LLM interpretation structures:

- `LLMDataType`
- `LLMStrategy`
- `LLMGateInterpretation`
- `LLMTermsInterpretation`
- `LLMInterpretation`

LLM is optional and not part of the deterministic collection contract.

Rules:

- LLM output is interpretation support, not final judgment.
- LLM must not override deterministic boundary signals.
- LLM must not approve Arthur collect.
- LLM must not relax raw/secret storage policy.

## 18. CLI Contract

Commands:

```powershell
scouter https://target.example --json --out report.json
scouter https://target.example --html --out report.html
scouter https://target.example --engage --transport curl_cffi --profile profile.json --json --out report.json
scouter https://target.example --json --no-browser-probe --out report.json
scouter https://target.example --version
```

Arguments:

- `url`
- `--version`
- `--ua`
- `--delay`
- `--json`
- `--html`
- `--out`
- `--out-dir`
- `--transport httpx|curl_cffi|playwright`
- `--profile`
- `--save-raw`
- `--max-requests`
- `--max-runtime`
- `--engage`
- `--force`
- `--llm`
- `--protocol`
- `--no-protocol`
- `--browser-probe`
- `--no-browser-probe`
- `--agent-prompt`
- `--verbose`

Output rules:

- JSON stdout contains no completion chatter.
- non-JSON progress/completion goes to stderr/stdout as CLI tests define.
- explicit `--out` refuses overwrite unless `--force`.
- auto-generated output paths avoid collision by suffix.
- `SCOUTER_OUTPUT_DIR` can be used for auto output.

## 19. MCP Contract

MCP wrapper: `scouter_mcp.py`

Tools:

- `scout_site(url) -> str`
- `scout_json(url) -> dict`
- `scout_protocol(url) -> dict`

MCP must preserve the same deterministic diagnostics and must not introduce collection approval semantics.

## 20. Module Map

Core modules:

```text
api_body_summary.py
api_candidates.py
bigarray_v0_2.py
browser_probe.py
detection.py
extract_arrays_v0_2.py
fetcher.py
fixtures_bigarray.py
llm_layer.py
playwright_phase2.py
profile_io.py
profile_phase2.py
protocol_builder.py
rendering.py
report_html.py
report_text.py
robots.py
rsc_payloads.py
schemas.py
scouter.py
scouter_mcp.py
signals_pro.py
```

Responsibility map:

| Module | Responsibility |
|---|---|
| `schemas.py` | dataclass/enums, version, shared output contract |
| `scouter.py` | CLI and orchestration |
| `robots.py` | robots fetch/parse |
| `fetcher.py` | HTTP fetch logic |
| `detection.py` / `signals_pro.py` | framework/access/gate signal detection |
| `api_candidates.py` | static/API candidate discovery |
| `api_body_summary.py` | bounded JSON body summary and classification |
| `playwright_phase2.py` | browser probe and observed API/cookie metadata |
| `profile_phase2.py` | profile-aware phase2 fetch |
| `protocol_builder.py` | ExecutionProtocol generation |
| `report_text.py` / `report_html.py` | report rendering |
| `llm_layer.py` | optional LLM support |
| `scouter_mcp.py` | MCP tools |

## 21. Storage And Secret Policy

Forbidden by default:

- raw cookie values
- raw token values
- raw auth header values
- raw browser storage values
- raw JSON response body from body_summary feature
- screenshot artifacts in sensitive/profile contexts
- query secret values in durable URL fields

Allowed:

- header names
- cookie names
- user-agent provided boolean
- profile transport summary
- body_summary structural field paths
- redacted sample scalar hints
- status/content-type/URL metadata
- boundary signals

Profile values are in-memory only.

## 22. Test Contract

Current test suite includes:

- `test_antibot_v0_3.py`
- `test_bigarray_v0_2.py`
- `test_browser_probe_v0_10_temp.py`
- `test_challenge_mock_v0_5.py`
- `test_challenge_phase2_v0_5.py`
- `test_challenge_v0_1.py`
- `test_chzzk_api_body_capture_v0_10.py`
- `test_cli_messages_v0_5.py`
- `test_completeness.py`
- `test_content_profile.py`
- `test_csr_detection.py`
- `test_engage_profile_v0_9.py`
- `test_extract_v0_2.py`
- `test_head_verify.py`
- `test_html_report_v0_5.py`
- `test_input_validation_v0_8.py`
- `test_llm_layer_v0_7.py`
- `test_merge.py`
- `test_modular_imports_v0_5.py`
- `test_official_paths.py`
- `test_pipeline_contract_v0_10.py`
- `test_playwright_phase2_v0_4.py`
- `test_protocol_v0_8.py`
- `test_report_text_professional_v0_8.py`
- `test_review_followups_v0_9.py`
- `test_review_improvements_v0_8.py`
- `test_robots_backlog.py`
- `test_selector_encoding.py`
- `test_sitemap_validation.py`
- `test_team_review_v0_2.py`
- `test_v0_1.py`
- `test_v0_2_integration.py`
- `test_v0_6a_aliases.py`
- `test_v0_6b_public_output_terms.py`
- `test_verification_gate_phase2_v0_6.py`

Required release checks:

- `py_compile` for modified modules
- version/UA tests
- CLI `--version`
- protocol contract tests
- API body summary tests when body summary rules change
- browser/profile tests when phase2 changes
- no live-site dependency in unit tests

v0.10.1 verification run:

- `test_chzzk_api_body_capture_v0_10.py`: PASS
- `test_cli_messages_v0_5.py`: PASS
- `test_pipeline_contract_v0_10.py`: PASS
- `test_review_improvements_v0_8.py`: PASS
- `test_v0_6a_aliases.py`: PASS
- py_compile: PASS

## 23. Known Limitations

- Charles can identify likely data surfaces, but it cannot prove final case meaning.
- Browser/API observation can be access-condition sensitive.
- API body summary is bounded and partial by design; it is not a raw archive.
- CHZZK profile promotion is specific to known channel API structure.
- VOD/card DOM remains contextual for profile intent.
- Clean protocol still requires Arthur inspect and intent alignment before collect draft.
- manual_review/restricted output is useful boundary evidence, not collect approval.
- Semorank/Aurolive not-run state must not be treated as source absence.

## 24. Change History

### v0.10.1

- Patch release for bounded API body summary support.
- CHZZK channel profile API classification added.
- Runtime/package version bumped to `0.10.1`.
- Default UA updated to `CharlesSmith/0.10.1`.
- Release note added: `RELEASE_NOTES_v0.10.1.md`.
- Local editable metadata verified as `scouter-charles 0.10.1`.

### v0.10.0

- Engage profile plus pipeline contract JSON for Arthur.
- browser_probe diagnostics for restricted/manual review protocols.
- profile/session redaction and raw artifact suppression.
- MCP `scout_json` and `scout_protocol`.

### Earlier lineage

- v0.9 Engage profile.
- v0.8 protocol/report improvements.
- v0.6 alias cleanup and public output terms.
- v0.5 HTML report and challenge phase2 improvements.

## 25. Build Instruction

Claude/Codex/runner instruction:

1. Do not add diagnostic behavior outside this spec without updating this spec.
2. Do not convert boundary signals into source absence.
3. Do not send manual_review/restricted/missing-plan protocols to Arthur collect.
4. Do not store raw secret values.
5. Do not store raw JSON bodies for API body summary.
6. Do not promote contextual-only endpoints for profile identity/current metrics.
7. If runtime behavior changes, update `schemas.VERSION`, `pyproject.toml`, release notes, tests, and this spec together.

