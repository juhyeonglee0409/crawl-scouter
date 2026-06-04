# Changelog

## v0.8

- Added rule-based execution protocol generation.
- Added Best Path trace, connection test, pagination plan, storage plan, verification plan, and agent prompt output.
- Added protocol implementation hints: sample record hints, JSON path hints, selector hints, and wait conditions.
- Demoted ad, tracking, auth, and docs API candidates from collection planning.
- Added release packaging, CLI input validation, and mypy static type checking baseline with incomplete signatures rejected.
- Refined the plain text report into a concise professional CLI format.
- Added `SCOUTER_OUTPUT_DIR` and `--out-dir` automatic report saving.
- Refined progress logs and completion copy to the Charles Smith scouting tone.

## v0.7

- Added optional LLM interpretation layer.
- Added sanitized LLM payload construction, mock client support, refusal fallback, and HTML/JSON LLM sections.
- Kept LLM disabled by default.

## v0.6

- Neutralized public terminology around verification gates and access control.
- Added Verification Gate Phase 2 browser diagnostics.
- Renamed the tool to Scouter with `scouter.py` and `ScoutReport` as canonical names.
- Removed legacy aliases.

## v0.5

- Split the monolith into focused modules.
- Added HTML reporting with Best Path, Estimated Work, Data Map, Blockers & Risks, and detailed Phase sections.
- Added 9-site live QA report set.

## v0.4

- Added Playwright Phase 2.
- Added CSR detection and rendered DOM/XHR/cookie observations.

## v0.3

- Added access-control signatures and provider detection.
- Integrated API, GraphQL, pagination, selector, encoding, and official-path signals.

## v0.2

- Added array detection and data-array scoring.
- Added HTML/script extraction and API candidate detection.
- Added SSR full/partial judgment helpers.

## v0.1

- Added HTTP probe and basic robots.txt diagnostics.
- Added framework marker detection, sitemap candidates, and text report output.
