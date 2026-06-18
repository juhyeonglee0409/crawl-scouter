# CrawlScouter v0.9 Release Notes

v0.9 = v0.8 diagnostics + Engage profile Phase 2 + Next.js RSC payload reporting.

Changes:

- Added `--transport`, `--profile`, `--save-raw`, `--max-requests`, `--max-runtime`, `--engage`, and `--force`.
- Added in-memory browser profile handling for headers, cookies, user-agent, and transport.
- Added `curl_cffi` support as an optional, lazy import.
- Added profile summaries that record names and status only; secret values are not written to reports or protocols.
- Added boundary signals and transport traces.
- Added profile Phase 2 reporting for checkpoint clearance.
- Added Next.js RSC payload candidate extraction and `rsc_payload` protocol path.
- Added collision-safe auto output names and explicit `--out` protection.

Fixture policy:

- Use `target.example` and synthetic cookie/header names only.
- Do not commit real domains, real browser cookie values, real profile exports, raw private HTML, or site-specific reports.
